# Auction Platform

A professional auction platform built with Django, featuring Solana blockchain integration for payments, wallet login, and Telegram notifications.

## Features

- User registration with Solana wallet (Phantom, etc.)
- One-time registration fee per auction (configurable, default 0.01 SOL)
- Admin panel to create and manage auctions (starting price, bid step, start/end times)
- Activate auctions before start time
- Place bids
- Telegram bot for checking active auctions and setting notifications
- Notifications for new bids (up to a threshold) and auction ending soon

## Setup

1. Install dependencies: `pip install -r requirements.txt`
2. Run migrations: `python manage.py migrate`
3. Create superuser: `python manage.py createsuperuser`
4. Collect static: `python manage.py collectstatic`
5. Run server: `python manage.py runserver` (dev) or use Gunicorn for production
6. For Telegram bot: Set TELEGRAM_BOT_TOKEN in env and run `python manage.py run_bot`

## Deployment

- Gunicorn: `gunicorn --bind unix:/path/to/bid.sock auction_platform.wsgi:application`
- Nginx: Configured to proxy to socket
- SSL: Enabled with Let's Encrypt
- Domain: bid.bidsolana.xyz

## Models

- User: Custom user with wallet_address and telegram_id
- Auction: Title, description, prices, times, active status
- Bid: User, auction, amount, timestamp
- AuctionParticipant: User registered for auction
- NotificationSetting: User preferences for notifications

## API Endpoints

- GET /api/auctions/ - List auctions
- POST /api/auctions/ - Create auction (admin)
- GET /api/auctions/<id>/ - Auction detail
- POST /api/bids/ - Place bid
- POST /api/login/ - Wallet login

## Frontend

Basic HTML templates with JS for wallet connection and bidding.

## Telegram Bot

Commands:
/start - Welcome
/active - List active auctions
/auction_<id> - Auction details

## Solana Integration

Currently mocked for development. To enable real Solana transactions:

- Set SOLANA_NETWORK=devnet in environment
- Use solana-py to handle payments on devnet for testing
- Update registration and bidding logic to interact with Solana blockchain