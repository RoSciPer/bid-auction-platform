import time
import logging
import os
import asyncio
from decimal import Decimal
from celery import shared_task
from django.utils import timezone
from django.db import transaction as db_transaction
from datetime import timedelta

from .models import PaymentTransaction, AuctionParticipant, Auction
from .views import verify_solana_transaction, get_onchain_balance

logger = logging.getLogger(__name__)


async def send_telegram_message(chat_id: str, text: str):
    """Send a message to a Telegram user."""
    import httpx
    
    token = os.getenv('TELEGRAM_BOT_TOKEN')
    if not token:
        logger.warning('TELEGRAM_BOT_TOKEN not set, cannot send notification')
        return False
    
    url = f"https://api.telegram.org/bot{token}/sendMessage"
    payload = {
        "chat_id": chat_id,
        "text": text,
        "parse_mode": "Markdown",
        "disable_web_page_preview": True
    }
    
    try:
        async with httpx.AsyncClient() as client:
            response = await client.post(url, json=payload, timeout=10)
            if response.status_code == 200:
                return True
            else:
                logger.warning(f'Failed to send Telegram message: {response.text}')
                return False
    except Exception as e:
        logger.exception(f'Error sending Telegram message: {e}')
        return False


@shared_task(bind=True)
def send_auction_notifications_task(self):
    """
    Celery task to send notifications about auctions starting soon.
    Runs every minute via celery beat and notifies users 5 minutes before auction start.
    """
    from users.models import User
    
    now = timezone.now()
    # Find auctions starting in the next 5-6 minutes that haven't been notified yet
    notify_window_start = now + timedelta(minutes=4)
    notify_window_end = now + timedelta(minutes=6)
    
    upcoming_auctions = Auction.objects.filter(
        start_time__gte=notify_window_start,
        start_time__lte=notify_window_end,
        is_active=False  # Not started yet
    )
    
    if not upcoming_auctions.exists():
        logger.debug('No auctions to notify about')
        return {'notified_auctions': 0, 'messages_sent': 0}
    
    # Get all users with telegram_id
    users_to_notify = User.objects.exclude(telegram_id__isnull=True).exclude(telegram_id='')
    
    if not users_to_notify.exists():
        logger.debug('No users to notify')
        return {'notified_auctions': 0, 'messages_sent': 0}
    
    messages_sent = 0
    auctions_notified = 0
    
    for auction in upcoming_auctions:
        time_until = auction.start_time - now
        minutes_until = int(time_until.total_seconds() / 60)
        
        notification_text = (
            f"🚨 *Auction Starting Soon!*\n\n"
            f"🏷️ *{auction.title}*\n"
            f"⏰ Starts in ~{minutes_until} minutes!\n\n"
            f"💵 Starting Price: `{auction.starting_price}` SOL\n"
            f"📝 Registration Fee: `{auction.registration_fee}` SOL\n"
            f"📈 Bid Step: `{auction.bid_step}` SOL\n\n"
            f"🔗 [Register & Join Now](https://bid.bidsolana.xyz/auctions/{auction.id})\n\n"
            f"Don't miss out! 🎯"
        )
        
        # Run async sending in sync context
        loop = asyncio.new_event_loop()
        asyncio.set_event_loop(loop)
        
        try:
            for user in users_to_notify:
                try:
                    success = loop.run_until_complete(
                        send_telegram_message(user.telegram_id, notification_text)
                    )
                    if success:
                        messages_sent += 1
                    # Small delay to avoid rate limiting
                    time.sleep(0.05)
                except Exception as e:
                    logger.warning(f'Failed to notify user {user.telegram_id}: {e}')
        finally:
            loop.close()
        
        auctions_notified += 1
        logger.info(f'Sent notifications for auction {auction.id}: {auction.title}')
    
    logger.info(f'Auction notifications sent: {auctions_notified} auctions, {messages_sent} messages')
    return {'notified_auctions': auctions_notified, 'messages_sent': messages_sent}


@shared_task(bind=True)
def send_outbid_notification_task(self, user_id: int, auction_id: int, new_bid_amount: str):
    """Send notification when a user is outbid."""
    from users.models import User
    
    try:
        user = User.objects.get(id=user_id)
        auction = Auction.objects.get(id=auction_id)
    except (User.DoesNotExist, Auction.DoesNotExist):
        return {'success': False, 'error': 'User or auction not found'}
    
    if not user.telegram_id:
        return {'success': False, 'error': 'User has no telegram_id'}
    
    notification_text = (
        f"⚠️ *You've Been Outbid!*\n\n"
        f"🏷️ *{auction.title}*\n"
        f"💰 New highest bid: `{new_bid_amount}` SOL\n"
        f"📈 Next bid amount: `{auction.next_bid_amount}` SOL\n\n"
        f"🔗 [Place Higher Bid](https://bid.bidsolana.xyz/auctions/{auction.id})\n\n"
        f"Don't let them win! 🎯"
    )
    
    loop = asyncio.new_event_loop()
    asyncio.set_event_loop(loop)
    
    try:
        success = loop.run_until_complete(
            send_telegram_message(user.telegram_id, notification_text)
        )
        return {'success': success}
    except Exception as e:
        logger.exception(f'Error sending outbid notification: {e}')
        return {'success': False, 'error': str(e)}
    finally:
        loop.close()


@shared_task(bind=True)
def send_win_notification_task(self, user_id: int, auction_id: int):
    """Send notification when a user wins an auction."""
    from users.models import User
    
    try:
        user = User.objects.get(id=user_id)
        auction = Auction.objects.get(id=auction_id)
    except (User.DoesNotExist, Auction.DoesNotExist):
        return {'success': False, 'error': 'User or auction not found'}
    
    if not user.telegram_id:
        return {'success': False, 'error': 'User has no telegram_id'}
    
    notification_text = (
        f"🎉 *Congratulations! You Won!*\n\n"
        f"🏷️ *{auction.title}*\n"
        f"💰 Winning bid: `{auction.current_highest_bid}` SOL\n\n"
        f"🎯 You are the winner of this auction!\n"
        f"Please visit our website to claim your prize.\n\n"
        f"🔗 [View Auction](https://bid.bidsolana.xyz/auctions/{auction.id})"
    )
    
    loop = asyncio.new_event_loop()
    asyncio.set_event_loop(loop)
    
    try:
        success = loop.run_until_complete(
            send_telegram_message(user.telegram_id, notification_text)
        )
        return {'success': success}
    except Exception as e:
        logger.exception(f'Error sending win notification: {e}')
        return {'success': False, 'error': str(e)}
    finally:
        loop.close()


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
