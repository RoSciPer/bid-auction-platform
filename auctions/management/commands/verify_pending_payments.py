"""
Management command to verify pending payment transactions.

Run continuously:
    python3 manage.py verify_pending_payments

Run once:
    python3 manage.py verify_pending_payments --once

Adjust check interval (default 30s):
    python3 manage.py verify_pending_payments --interval=60
"""

from django.core.management.base import BaseCommand
from django.utils import timezone
from auctions.models import PaymentTransaction, AuctionParticipant
from auctions.views import verify_solana_transaction
from decimal import Decimal
import time
import logging

logger = logging.getLogger(__name__)


class Command(BaseCommand):
    help = 'Verify pending payment transactions in the background'

    def add_arguments(self, parser):
        parser.add_argument(
            '--once',
            action='store_true',
            help='Run verification once and exit',
        )
        parser.add_argument(
            '--interval',
            type=int,
            default=30,
            help='Check interval in seconds (default: 30)',
        )
        parser.add_argument(
            '--max-age',
            type=int,
            default=3600,
            help='Maximum age of pending transactions to check in seconds (default: 3600 = 1 hour)',
        )

    def handle(self, *args, **options):
        run_once = options['once']
        interval = options['interval']
        max_age_seconds = options['max_age']

        self.stdout.write(self.style.SUCCESS(
            f'Starting pending payment verifier (interval={interval}s, max_age={max_age_seconds}s, once={run_once})'
        ))

        while True:
            try:
                self.verify_pending_transactions(max_age_seconds)
            except Exception as e:
                logger.exception('Error in verification loop: %s', e)
                self.stdout.write(self.style.ERROR(f'Error: {e}'))

            if run_once:
                self.stdout.write(self.style.SUCCESS('Verification complete (once mode)'))
                break

            time.sleep(interval)

    def verify_pending_transactions(self, max_age_seconds):
        """Check all pending transactions and verify them on-chain."""
        from django.db import transaction as db_transaction
        
        now = timezone.now()
        cutoff_time = now - timezone.timedelta(seconds=max_age_seconds)

        # Get all unverified transactions within the time window
        pending_txs = PaymentTransaction.objects.filter(
            verified=False,
            created_at__gte=cutoff_time
        ).select_related('user', 'auction').order_by('created_at')

        count = pending_txs.count()
        if count == 0:
            logger.debug('No pending transactions to verify')
            return

        self.stdout.write(f'Checking {count} pending transaction(s)...')

        verified_count = 0
        failed_count = 0
        still_pending_count = 0

        for tx in pending_txs:
            try:
                # Re-verify the transaction
                if tx.transaction_type == 'registration':
                    expected_amount = tx.auction.registration_fee
                elif tx.transaction_type == 'loan':
                    # Try to extract loan amount from tx.amount_sol (which should be 5% of loan)
                    # loan_cost = loan_amount * 0.05, so expected = tx.amount_sol
                    expected_amount = tx.amount_sol
                else:
                    logger.warning('Unknown transaction type: %s', tx.transaction_type)
                    continue

                verification = verify_solana_transaction(
                    tx.signature,
                    tx.to_address,
                    expected_amount
                )

                if verification.get('verified'):
                    # Transaction is now verified - update record and complete the action
                    with db_transaction.atomic():
                        tx.verified = True
                        tx.verified_at = now
                        tx.from_address = verification.get('from_address', tx.from_address)
                        tx.amount_sol = verification.get('amount_sol', tx.amount_sol)
                        tx.save()

                        # Complete the registration or loan
                        if tx.transaction_type == 'registration':
                            participant, created = AuctionParticipant.objects.get_or_create(
                                user=tx.user,
                                auction=tx.auction
                            )
                            if not participant.paid_fee:
                                participant.paid_fee = True
                                participant.save()
                                logger.info('Completed registration for pending tx: user=%s auction=%s sig=%s',
                                          tx.user, tx.auction.pk, tx.signature[:16])
                        elif tx.transaction_type == 'loan':
                            # Calculate loan amount from payment (loan_cost = loan_amount * 0.05)
                            loan_cost = verification.get('amount_sol', tx.amount_sol)
                            loan_amount = loan_cost / Decimal('0.05')
                            
                            participant = AuctionParticipant.objects.filter(
                                user=tx.user,
                                auction=tx.auction
                            ).first()
                            
                            if participant and participant.paid_fee:
                                participant.loan_amount += loan_amount
                                participant.save()
                                logger.info('Completed loan for pending tx: user=%s auction=%s loan=%s sig=%s',
                                          tx.user, tx.auction.pk, loan_amount, tx.signature[:16])

                    self.stdout.write(self.style.SUCCESS(
                        f'✓ Verified: {tx.transaction_type} {tx.signature[:12]}... ({verification.get("amount_sol")} SOL)'
                    ))
                    verified_count += 1

                else:
                    error = verification.get('error', 'Unknown error')
                    if 'not found' in error.lower() or 'pending' in error.lower():
                        # Still pending
                        logger.debug('Transaction still pending: sig=%s error=%s', tx.signature[:16], error)
                        still_pending_count += 1
                    else:
                        # Failed verification
                        logger.warning('Transaction verification failed: sig=%s error=%s', tx.signature[:16], error)
                        self.stdout.write(self.style.WARNING(
                            f'⚠ Failed: {tx.signature[:12]}... - {error}'
                        ))
                        failed_count += 1

            except Exception as e:
                logger.exception('Error verifying transaction %s: %s', tx.signature[:16], e)
                failed_count += 1

        # Summary
        if verified_count > 0 or failed_count > 0:
            self.stdout.write(
                f'Summary: {verified_count} verified, {still_pending_count} still pending, {failed_count} failed'
            )
