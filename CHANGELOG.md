# Auction Platform — Recent Updates

## Summary of Changes (December 2025)

This update implements a comprehensive security and admin enhancement package:

### 1. **AdminWallet Management System**
- Dynamic wallet rotation for payment reception
- CSV import for bulk wallet address management
- Round-robin distribution across multiple admin wallets
- Usage tracking and statistics

### 2. **On-Chain Transaction Verification**
- All payments (registration & loans) now verified on Solana blockchain
- Backend validates transaction signatures via RPC
- Replay attack protection (signature deduplication)
- `PaymentTransaction` model logs all verified payments

### 3. **Enhanced Admin Panel**
- Full wallet addresses displayed in Bid listings (no truncation)
- Inline bid viewing within Auction admin
- CSV import interfaces for admin wallets and simulation participants
- Transaction history and audit logs

### 4. **Auction Simulation System**
- Configure "bot participants" that bid without fees
- Random timing intervals (configurable min/max)
- Management command for running simulations: `python3 manage.py run_simulation`
- Production-ready with systemd integration

### 5. **Frontend Security Improvements**
- Removed hardcoded admin wallet addresses
- Dynamic wallet fetching via `/api/next_admin_wallet/`
- Transaction signatures sent to backend for verification
- CSRF protection for all payment endpoints

---

## Quick Start

### Install Dependencies

```bash
pip install -r requirements.txt
```

### Run Migrations

```bash
python3 manage.py migrate
```

### Setup Admin Wallets

1. Login to admin panel: `/admin/`
2. Navigate to **Auctions → Admin wallets**
3. Click **"IMPORT WALLETS FROM CSV"**
4. Upload CSV with one Solana address per line

### Configure Simulation (Optional)

1. Go to **Auctions → Simulation participants**
2. Import CSV of test wallet addresses
3. Create **Simulation config** for desired auction:
   - Set min/max interval (seconds)
   - Set bid probability (0-1)
   - Enable simulation

4. Run simulation:
```bash
python3 manage.py run_simulation --auction-id=1
```

---

## API Changes

### New Endpoint

**GET `/next_admin_wallet/`**
- Returns next admin wallet in rotation
- No auth required (public endpoint for payment flow)

### Updated Endpoints

**POST `/register/<auction_id>/`**
- Now requires: `signature` (tx sig) and `to_address` (recipient)
- Verifies on-chain before registration

**POST `/take_loan/<auction_id>/`**
- Now requires: `loan_amount`, `signature`, `to_address`
- Verifies payment on-chain before granting loan

---

## Documentation

- **Admin Panel Guide**: [ADMIN_DOCUMENTATION.md](ADMIN_DOCUMENTATION.md)
- Full setup, CSV formats, simulation config, and troubleshooting

---

## Security Notes

✅ **Implemented:**
- On-chain transaction verification
- Replay protection (signature tracking)
- Server-side wallet rotation
- Simulation participant whitelisting

⚠️ **Recommendations:**
- Keep admin wallet private keys secure (never in code/frontend)
- Use env vars for sensitive config
- Monitor `PaymentTransaction` logs for anomalies
- Rate-limit `/next_admin_wallet/` if abuse detected

---

## Testing

```bash
# Test wallet rotation
curl http://localhost:8000/next_admin_wallet/

# Run simulation once
python3 manage.py run_simulation --auction-id=1 --once

# Check admin panel
open http://localhost:8000/admin/
```

---

## Production Deployment

1. Install `base58` package: `pip install base58`
2. Run migrations: `python3 manage.py migrate`
3. Setup admin wallets via CSV import
4. Configure Solana RPC endpoint (mainnet vs devnet)
5. Setup systemd service for continuous simulation (see ADMIN_DOCUMENTATION.md)

---

## Support

For questions or issues, refer to:
- [ADMIN_DOCUMENTATION.md](ADMIN_DOCUMENTATION.md) — detailed admin workflows
- Django logs: Check for `auctions.views` logger output
- Admin panel: `/admin/auctions/paymenttransaction/` for payment audit trail

---

**Version:** 2.0  
**Last Updated:** December 16, 2025
