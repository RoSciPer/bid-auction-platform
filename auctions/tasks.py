import time
import logging
from decimal import Decimal
from celery import shared_task
from django.utils import timezone
from django.db import transaction as db_transaction

from .models import PaymentTransaction, AuctionParticipant
from .views import verify_solana_transaction, get_onchain_balance

logger = logging.getLogger(__name__)


@shared_task(bind=True)
def verify_pending_payments_task(self, max_age_seconds=3600, batch_size=100):
    """Celery task to verify pending PaymentTransaction rows in batches."""
    now = timezone.now()
    cutoff_time = now - timezone.timedelta(seconds=int(max_age_seconds))

    qs = PaymentTransaction.objects.filter(verified=False, created_at__gte=cutoff_time).select_related('user', 'auction').order_by('created_at')
    total = qs.count()
    if total == 0:
        logger.debug('No pending transactions to verify')
        return {'checked': 0}

    logger.info('verify_pending_payments_task: checking %s pending txs in batches of %s', total, batch_size)

    offset = 0
    verified = 0
    failed = 0
    still_pending = 0

    while offset < total:
        batch = list(qs[offset:offset + int(batch_size)])
        txs_to_update = []
        participants_to_update = []
        for tx in batch:
            try:
                if tx.transaction_type == 'registration':
                    expected_amount = tx.auction.registration_fee
                elif tx.transaction_type == 'loan':
                    expected_amount = tx.amount_sol
                else:
                    logger.warning('Unknown tx type: %s', tx.transaction_type)
                    continue

                verification = verify_solana_transaction(tx.signature, tx.to_address, expected_amount)

                if verification.get('verified'):
                    # mark tx for bulk update
                    tx.verified = True
                    tx.verified_at = timezone.now()
                    tx.from_address = verification.get('from_address', tx.from_address)
                    tx.amount_sol = verification.get('amount_sol', tx.amount_sol)
                    txs_to_update.append(tx)

                    if tx.transaction_type == 'registration':
                        participant, created = AuctionParticipant.objects.get_or_create(user=tx.user, auction=tx.auction)
                        if not participant.paid_fee:
                            participant.paid_fee = True
                            participants_to_update.append(participant)
                            logger.info('Completed registration for tx %s', tx.signature[:12])
                    elif tx.transaction_type == 'loan':
                        loan_cost = verification.get('amount_sol', tx.amount_sol)
                        loan_amount = (Decimal(loan_cost) / Decimal('0.05')) if loan_cost is not None else None
                        participant = AuctionParticipant.objects.filter(user=tx.user, auction=tx.auction).first()
                        if participant and participant.paid_fee and loan_amount is not None:
                            participant.loan_amount += loan_amount
                            participants_to_update.append(participant)
                            logger.info('Applied loan for tx %s amount %s', tx.signature[:12], loan_amount)

                    verified += 1
                else:
                    error = verification.get('error', '')
                    if 'not found' in error.lower() or 'pending' in error.lower():
                        still_pending += 1
                    else:
                        logger.warning('Verification failed for %s: %s', tx.signature[:12], error)
                        failed += 1

            except Exception as e:
                logger.exception('Error verifying tx %s: %s', getattr(tx, 'signature', 'unknown')[:12], e)
                failed += 1

        # perform bulk updates for this batch
        try:
            if txs_to_update:
                PaymentTransaction.objects.bulk_update(txs_to_update, ['verified', 'verified_at', 'from_address', 'amount_sol'])
            if participants_to_update:
                AuctionParticipant.objects.bulk_update(participants_to_update, ['paid_fee', 'loan_amount'])
        except Exception:
            logger.exception('Bulk update failed; falling back to individual saves')
            for t in txs_to_update:
                try:
                    t.save()
                except Exception:
                    logger.exception('Failed to save tx %s', getattr(t, 'signature', ''))
            for p in participants_to_update:
                try:
                    p.save()
                except Exception:
                    logger.exception('Failed to save participant %s', getattr(p, 'id', ''))

        offset += int(batch_size)
        # small pause to avoid tight loop
        time.sleep(0.05)

    logger.info('verify_pending_payments_task: done verified=%s still_pending=%s failed=%s', verified, still_pending, failed)
    return {'verified': verified, 'still_pending': still_pending, 'failed': failed}


@shared_task(bind=True)
def check_account_balances_task(self, batch_size=100, auction_id=None):
    """Celery task to refresh participant on-chain balances in batches."""
    qs = AuctionParticipant.objects.select_related('user')
    if auction_id:
        qs = qs.filter(auction_id=auction_id)
    total = qs.count()
    if total == 0:
        logger.debug('No participants to check')
        return {'checked': 0}

    offset = 0
    checked = 0
    while offset < total:
        batch = qs[offset:offset + int(batch_size)]
        for p in batch:
            wallet = getattr(p.user, 'wallet_address', None)
            if not wallet:
                continue
            try:
                bal = get_onchain_balance(wallet)
                if bal is not None:
                    # only set if None to avoid overwriting registration snapshot
                    if p.wallet_balance_at_registration is None:
                        p.wallet_balance_at_registration = bal
                        p.save(update_fields=['wallet_balance_at_registration'])
                    checked += 1
            except Exception:
                logger.exception('Failed to fetch balance for %s', wallet)
        offset += int(batch_size)
        time.sleep(0.05)

    logger.info('check_account_balances_task: checked=%s', checked)
    return {'checked': checked}
