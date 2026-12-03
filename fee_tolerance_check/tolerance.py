from decimal import Decimal, ROUND_CEILING, localcontext
from typing import List, NamedTuple, Optional, Tuple
from .fees import Fee


def fmt(value: Decimal) -> str:
    with localcontext() as context:
        context.prec = max(28, len(value.as_tuple().digits))
        text = format(value.normalize(), 'f')
    if '.' not in text:
        return text + '.00'
    return text + '0' * max(0, 2 - len(text.split('.')[1]))


def escape(value: str) -> str:
    return value[:40].encode('unicode_escape').decode('ascii') + ('...' if len(value) > 40 else '')


def bucket_of(fee: Fee) -> str:
    if fee.kind in ('prepaid_interest', 'property_insurance', 'escrow', 'property_tax'):
        return 'unlimited'
    if fee.kind == 'recording_fee':
        return 'ten_percent'
    if fee.kind in ('transfer_tax', 'lender_credit'):
        return 'zero'
    if fee.paid_to in ('creditor', 'broker'):
        # Fees the creditor or broker retains are zero tolerance even when the
        # service is optional (12 CFR 1026.19(e)(3)(i)).
        return 'zero'
    if not fee.required:
        # Optional third-party services, which may be paid to affiliates of the
        # creditor (12 CFR 1026.19(e)(3)(iii)(B)).
        return 'unlimited'
    if fee.paid_to == 'affiliate':
        return 'zero'
    if fee.paid_to == 'government':
        return 'unlimited'
    if not fee.shoppable:
        return 'zero'
    return 'unlimited' if fee.on_list == 'N' else 'ten_percent'


class Finding(NamedTuple):
    row: int
    fee_id: str
    rule: str
    detail: str


class Result(NamedTuple):
    findings: List[Finding]
    totals: List[Tuple[str, str]]
    zero_excess: Decimal
    ten_excess: Decimal


def analyze(fees: List[Fee], stated: Optional[Decimal]) -> Result:
    amounts = [amount for fee in fees for amount in (fee.le_amount, fee.cd_amount, fee.revised_amount) if amount is not None]
    if stated is not None:
        amounts.append(stated)
    precision = max([28] + [len(amount.as_tuple().digits) + abs(amount.as_tuple().exponent) for amount in amounts])
    with localcontext() as context:
        context.prec = precision + len(str(len(fees) + 1)) + 10
        return _analyze(fees, stated)


def _ten_percent_changed_status(ten_fees: List[Fee]) -> Tuple[bool, bool]:
    """Return (changed_exceeds_limit, order_ambiguous) for performed 10% fees."""
    gated_reasons = ('changed_circumstance', 'eligibility')
    other_reasons = ('consumer_request', 'expiration', 'construction_delay')
    original_ten = sum((fee.le_amount or Decimal(0) for fee in ten_fees), Decimal(0))
    changed_deltas = [
        fee.revised_amount - (fee.le_amount or Decimal(0))
        for fee in ten_fees
        if fee.revised_amount is not None and fee.revision_reason in gated_reasons
    ]
    changed_deltas = [delta for delta in changed_deltas if delta != 0]
    other_deltas = [
        fee.revised_amount - (fee.le_amount or Decimal(0))
        for fee in ten_fees
        if fee.revised_amount is not None and fee.revision_reason in other_reasons
    ]
    other_deltas = [delta for delta in other_deltas if delta != 0]
    changed_sum = sum(changed_deltas, Decimal(0))
    changed_exceeds_limit = changed_sum > original_ten * Decimal('0.10')
    if not changed_deltas:
        return False, False
    base_low = original_ten + sum((delta for delta in other_deltas if delta < 0), Decimal(0))
    base_high = original_ten + sum((delta for delta in other_deltas if delta > 0), Decimal(0))
    positive_changed = sum((delta for delta in changed_deltas if delta > 0), Decimal(0))
    if positive_changed <= base_low * Decimal('0.10'):
        return False, False
    if all(delta > 0 for delta in changed_deltas) and changed_sum > base_high * Decimal('0.10'):
        if len(changed_deltas) == 1:
            return True, False
        min_delta = min(changed_deltas)
        prefix_max = changed_sum - min_delta
        if prefix_max <= base_low * Decimal('0.10') or min_delta > (base_high + prefix_max) * Decimal('0.10'):
            return True, False
    return changed_exceeds_limit, True


def _analyze(fees: List[Fee], stated: Optional[Decimal]) -> Result:
    findings = []  # type: List[Finding]
    totals = []  # type: List[Tuple[str, str]]
    zero = Decimal(0)
    ten_original = Decimal(0)
    ten_revised = Decimal(0)
    actual = Decimal(0)
    credit_rows = []  # type: List[Tuple[Fee, Decimal, Decimal, bool]]
    reasons = ('changed_circumstance', 'eligibility', 'consumer_request', 'rate_lock', 'expiration', 'construction_delay')
    gated_reasons = ('changed_circumstance', 'eligibility')
    # changed_circumstance (12 CFR 1026.19(e)(3)(iv)(A)) and eligibility
    # (12 CFR 1026.19(e)(3)(iv)(B)) are gated by the >10% aggregate threshold;
    # the CSV does not record event timing.
    ten_fees = [fee for fee in fees if bucket_of(fee) == 'ten_percent' and fee.performed]
    changed_exceeds_limit, order_ambiguous = _ten_percent_changed_status(ten_fees)
    if order_ambiguous:
        totals.append(('revision-order-unknown',
                       'multiple revisions may have different event order; aggregate excess is provisional'))
    for fee in fees:
        orig_baseline = fee.le_amount if fee.le_amount is not None else Decimal(0)
        baseline = orig_baseline
        credit_capped = False
        eligible_revised = orig_baseline
        rule, detail = '', ''
        if fee.revised_amount is not None:
            is_rate_lock_eligible = (
                (fee.kind in ('lender_credit', 'prepaid_interest') and fee.rate_dependent != 'N')
                or fee.rate_dependent == 'Y'
            )
            if fee.revision_reason not in reasons:
                rule, detail = 'revision-no-reason', 'revised amount has no allowed reason'
            elif fee.revision_reason == 'rate_lock' and not is_rate_lock_eligible:
                rule, detail = 'rate-lock-scope', 'rate_lock applies only to interest-rate-dependent charges and lender credits'
            elif (bucket_of(fee) != 'ten_percent'
                  or fee.revision_reason not in gated_reasons
                  or changed_exceeds_limit):
                eligible_revised = fee.revised_amount
                if fee.kind == 'lender_credit' and fee.revision_reason != 'rate_lock':
                    # Comment 19(e)(3)(iv)-2: a revision counts only to the
                    # extent it increased the charge. A larger credit is a
                    # smaller charge, so only a rate lock may raise the
                    # credit baseline. This is decided on the aggregate of
                    # these rows below, so a reallocation cannot lower it.
                    credit_capped = True
                if fee.kind != 'lender_credit' and bucket_of(fee) != 'ten_percent':
                    baseline = max(baseline, fee.revised_amount)
        elif fee.revision_reason:
            rule, detail = 'reason-no-amount', 'reason given but no revised amount'
        if rule:
            findings.append(Finding(fee.row, fee.fee_id, rule, detail))
        bucket = bucket_of(fee)
        if bucket == 'zero':
            if fee.kind == 'lender_credit':
                credit_rows.append((fee, orig_baseline, eligible_revised, credit_capped))
            else:
                excess = fee.cd_amount - baseline
                if excess > 0:
                    zero += excess
                    detail = '{} is above the baseline {} by {}'.format(fmt(fee.cd_amount), fmt(baseline), fmt(excess))
                    findings.append(Finding(fee.row, fee.fee_id, 'zero-tolerance', detail))
        elif bucket == 'ten_percent':
            if fee.performed:
                ten_original += orig_baseline
                ten_revised += max(orig_baseline, eligible_revised)
            actual += fee.cd_amount
    estimate = max(ten_original, ten_revised)
    if credit_rows:
        # A valid rate_lock revision replaces the estimate in either
        # direction; an invalid revision already fell back per row. Other
        # valid revisions may lower the credit total but never raise it, and
        # that is decided on their aggregate (500+500 revised to 300+700
        # keeps a 1000 baseline).
        direct = sum((item_rev for _, _, item_rev, capped in credit_rows if not capped), Decimal(0))
        capped_orig = sum((item_orig for _, item_orig, _, capped in credit_rows if capped), Decimal(0))
        capped_rev = sum((item_rev for _, _, item_rev, capped in credit_rows if capped), Decimal(0))
        credit_baseline = direct + min(capped_orig, capped_rev)
        credit_actual = sum((item_fee.cd_amount for item_fee, _, _, _ in credit_rows), Decimal(0))
        credit_excess = credit_baseline - credit_actual
        if credit_excess > 0:
            zero += credit_excess
            if len(credit_rows) == 1:
                only_fee = credit_rows[0][0]
                detail = 'credit fell from {} to {} by {}'.format(fmt(credit_baseline), fmt(credit_actual), fmt(credit_excess))
                findings.append(Finding(only_fee.row, only_fee.fee_id, 'zero-tolerance', detail))
            else:
                detail = 'lender credit total fell from {} to {} by {}'.format(fmt(credit_baseline), fmt(credit_actual), fmt(credit_excess))
                totals.append(('zero-tolerance', detail))
    limit = estimate * Decimal('1.10')
    ten = Decimal(0)
    if actual > limit:
        ten = (actual - limit).quantize(Decimal('0.01'), rounding=ROUND_CEILING)
        totals.append(('ten-percent', 'actual {} is above 110 percent of the estimated {}, which is {}, by {}'.format(fmt(actual), fmt(estimate), fmt(limit), fmt(ten))))
    if stated is not None and stated != zero + ten:
        totals.append(('stated-excess-mismatch', 'stated {} but the computed total excess is {}'.format(fmt(stated), fmt(zero + ten))))
    order = {'revision-no-reason': 0, 'reason-no-amount': 1, 'rate-lock-scope': 2, 'zero-tolerance': 3}
    findings.sort(key=lambda item: (item.row, order[item.rule], item.fee_id, item.detail))
    return Result(findings, totals, zero, ten)
