# Pending Payment Verifier Setup

## Automātiska Palaišana (Recommended)

```bash
# 1. Copy service file to systemd
sudo cp /opt/projects/bid/deploy/systemd/auction-payment-verifier.service /etc/systemd/system/

# 2. Reload systemd
sudo systemctl daemon-reload

# 3. Enable service (start on boot)
sudo systemctl enable auction-payment-verifier

# 4. Start service
sudo systemctl start auction-payment-verifier

# 5. Check status
sudo systemctl status auction-payment-verifier

# 6. View logs
sudo journalctl -u auction-payment-verifier -f
```

## Manuāla Palaišana

```bash
# Run once (test)
cd /opt/projects/bid
./venv/bin/python manage.py verify_pending_payments --once

# Run continuously with default settings (30s interval, 1h max age)
./venv/bin/python manage.py verify_pending_payments

# Custom interval (60s) and max age (2h)
./venv/bin/python manage.py verify_pending_payments --interval=60 --max-age=7200
```

## Troubleshooting

### Service nepalaidzas:

```bash
# Check logs
sudo journalctl -u auction-payment-verifier -n 50

# Check if virtualenv path is correct
ls -la /opt/projects/bid/venv/bin/python

# Test manually
cd /opt/projects/bid && ./venv/bin/python manage.py verify_pending_payments --once
```

### Solana RPC problēmas:

- Default: `https://api.devnet.solana.com`
- Mainnet: mainiet `Client('https://api.mainnet-beta.solana.com')` failā `auctions/views.py`
- Alternatīvs RPC: izmantojiet Helius, QuickNode vai citus RPC providerus

### Pārāk daudz pending tx:

```bash
# Palieliniet interval
sudo systemctl edit auction-payment-verifier

# Add:
[Service]
ExecStart=
ExecStart=/opt/projects/bid/venv/bin/python manage.py verify_pending_payments --interval=60 --max-age=3600

# Reload
sudo systemctl daemon-reload
sudo systemctl restart auction-payment-verifier
```

## Konfigurācijas Parametri

- `--interval`: Check interval seconds (default: 30)
- `--max-age`: Maximum age of pending transactions to check in seconds (default: 3600 = 1h)
- `--once`: Run verification once and exit (useful for testing)
