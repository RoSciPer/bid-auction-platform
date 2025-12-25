# Admin Panel Uzlabojumi un Dokumentācija

## 1. Admin Wallet Pārvaldība (Maksājumu Saņēmēju Adreses)

### Kā importēt wallet adreses no CSV:

1. Atveriet Django admin: `/admin/auctions/adminwallet/`
2. Klikšķiniet uz "IMPORT WALLETS FROM CSV" pogas
3. Augšupielādējiet CSV failu ar vienām maka adresēm katrā rindā

**CSV formāts:**
```
mfMhk6pwtKY4DvSFzt24boY3g9AuRmQzpJojSVKmCLC
7xKXtg2CW87d97TXJSDpbD5jBkheTqA83TZRuJosgAsU
3xKXtg2CW87d97TXJSDpbD5jBkheTqA83TZRuJosgXyZ
```

### Kā darbojas rotācija:

- Kad klients veic maksājumu (reģistrācija vai aizdevums), serveris izsauc `/api/next_admin_wallet/`
- API endpoint atgriež nākamo aktīvo adresi pēc round-robin principa
- Kad adreses beidzas sarakstā, rotācija sākas no jauna
- Katrai adresei tiek uzskaitīts `usage_count` un `last_used_at`

### Drošība:

- Backend verificē katru transakciju on-chain (Solana RPC `getTransaction`)
- Pārbauda: saņēmējs, summa, apstiprinājums
- Tx signature nevar izmantot atkārtoti (replay protection)
- Privātās atslēgas nav frontendā — klients tikai paraksta un nosūta signature

---

## 2. Bids (Solījumi) Admin Skatā

### Uzlabojumi:

- **Pilna wallet adrese**: `Bid` admin sarakstā redzama pilna lietotāja wallet adrese (bez truncate)
- **Grupēšana pa izsolēm**: 
  - Opcija 1: Izmantojiet `list_filter` pa `auction` lai filtrētu bids pēc izsoles
  - Opcija 2: Apskatiet izsoli admin `/admin/auctions/auction/` un skatiet inline `Bid` un `AuctionParticipant` ierakstus tajā pašā skatā

### Kā apskatīt visus solījumus konkrētai izsolei:

1. Atveriet `/admin/auctions/bid/`
2. Izmantojiet filter "By auction" pa labi, izvēlieties izsoli
3. Vai: atveriet izsoli `/admin/auctions/auction/<id>/change/` un ritiniet uz leju līdz "Bids" inline sekcijai

---

## 3. Simulācijas Funkcionalitāte

### Ko tā dara:

- Ļauj pievienot "simulētus dalībniekus" izsolē, kas var solīt bez reģistrācijas maksas
- Automātiski veic likmes no šīm adresēm ar konfigurējamiem random laika intervāliem
- Rada ilūziju aktīvas izsoles frontendā

### Kā iestatīt simulāciju:

#### 3.1. Pievienot simulācijas dalībniekus:

1. Atveriet `/admin/auctions/simulationparticipant/`
2. Klikšķiniet "IMPORT SIMULATION PARTICIPANTS FROM CSV"
3. Izvēlieties izsoli no dropdown
4. Augšupielādējiet CSV ar wallet adresēm (formāts tāds pats kā AdminWallet)

**CSV formāts:**
```
SimAddr1xKXtg2CW87d97TXJSDpbD5jBkheTqA83
SimAddr2mfMhk6pwtKY4DvSFzt24boY3g9AuRmQz
SimAddr3xKXtg2CW87d97TXJSDpbD5jBkheTqA83
```

#### 3.2. Konfigurēt simulācijas parametrus:

1. Atveriet `/admin/auctions/simulationconfig/`
2. Izveidojiet jaunu SimulationConfig izsolei:
   - **Auction**: izvēlieties izsoli
   - **Enabled**: atzīmējiet, lai aktivizētu simulāciju
   - **Min interval seconds**: minimālais laiks starp simulētām likmēm (piem., 60)
   - **Max interval seconds**: maksimālais laiks (piem., 360 = 6 min)
   - **Bid probability**: varbūtība (0-1) ka simulācija notiks (piem., 0.8 = 80%)

#### 3.3. Palaist simulācijas skriptu:

```bash
# Palaist vienreiz konkrētai izsolei
python3 manage.py run_simulation --auction-id=1 --once

# Palaist continuous režīmā (background) konkrētai izsolei
python3 manage.py run_simulation --auction-id=1

# Palaist simulāciju visām izsolēm ar enabled=True
python3 manage.py run_simulation --all

# Izmainīt pārbaudes intervālu (default: 30s)
python3 manage.py run_simulation --all --interval=60
```

**Background palaiļana (production):**

Izmantojiet `systemd` service vai `screen`/`tmux`:

```bash
# Ar screen
screen -dmS auction_sim python3 manage.py run_simulation --all

# Apskatīt log
screen -r auction_sim
```

**Vai izveidojiet systemd service** `/etc/systemd/system/auction-simulation.service`:

```ini
[Unit]
Description=Auction Simulation Service
After=network.target

[Service]
Type=simple
User=www-data
WorkingDirectory=/opt/projects/bid
ExecStart=/usr/bin/python3 manage.py run_simulation --all
Restart=always

[Install]
WantedBy=multi-user.target
```

Aktivizējiet:
```bash
sudo systemctl enable auction-simulation
sudo systemctl start auction-simulation
sudo systemctl status auction-simulation
```

---

## 4. Payment Transaction Logs

### Apskatīt maksājumu vēsturi:

1. Atveriet `/admin/auctions/paymenttransaction/`
2. Redzēsiet visus verificētos maksājumus:
   - Transaction type (registration / loan)
   - Signature (saīsinātā)
   - User wallet
   - Amount (SOL)
   - Verified status
   - Timestamps

### Izmantojums:

- Audits un grāmatvedība
- Verificēt, ka maksājumi ir notikuši on-chain
- Atkļūdošanai, ja lietotājs ziņo par problēmu

---

## 5. Drošības Uzlabojumi

### Kas tika mainīts:

1. **Statiskā adrese noņemta**: frontend vairs neizmanto hardkodētu `adminWallet`
2. **Server-side wallet rotācija**: `/api/next_admin_wallet/` dinamisk nodrošina nākamo adresi
3. **On-chain verifikācija**: backend pārbauda katru transakciju ar Solana RPC pirms atzīt maksājumu
4. **Replay protection**: signatures tiek ierakstīti DB; dublikāti tiek noraidīti
5. **Simulācijas dalībnieki**: var reģistrēties bez maksas (filtrēti pēc wallet saraksta)

---

## 6. API Izmaiņas

### Jaunais endpoint:

**GET /next_admin_wallet/**

Atgriež nākamo admin wallet adresi rotācijā.

Response:
```json
{
  "address": "mfMhk6pwtKY4DvSFzt24boY3g9AuRmQzpJojSVKmCLC",
  "index": 0,
  "wallet_id": 1
}
```

### Atjaunotie endpoints:

**POST /register/<auction_id>/**

Tagad pieprasa:
```json
{
  "signature": "5xKXtg...",
  "to_address": "mfMhk6pwtKY4DvSFzt24boY3g9AuRmQzpJojSVKmCLC"
}
```

**POST /take_loan/<auction_id>/**

Tagad pieprasa:
```json
{
  "loan_amount": 5.0,
  "signature": "5xKXtg...",
  "to_address": "mfMhk6pwtKY4DvSFzt24boY3g9AuRmQzpJojSVKmCLC"
}
```

---

## 7. Testing

### Pārbaudīt wallet rotāciju:

```bash
# Izveidot test wallets
python3 manage.py shell
>>> from auctions.models import AdminWallet
>>> AdminWallet.objects.create(address='test1...', index=0, active=True)
>>> AdminWallet.objects.create(address='test2...', index=1, active=True)
>>> AdminWallet.objects.create(address='test3...', index=2, active=True)

# Pārbaudīt rotāciju
curl http://localhost:8000/next_admin_wallet/
# Atkārtoti - vajadzētu dabūt nākamo adresi
curl http://localhost:8000/next_admin_wallet/
```

### Pārbaudīt simulāciju:

```bash
# Izveidot simulācijas dalībniekus un config (admin panel vai shell)
# Palaist simulāciju
python3 manage.py run_simulation --auction-id=1 --once

# Pārbaudīt logus
tail -f /var/log/django/app.log
```

---

## 8. Pending Transaction Handling (Gaidošās Transakcijas)

### Ko tā dara:

- Ja Solana RPC neatgriež transakciju uzreiz (pending), sistēma ieraksta to kā `PaymentTransaction` ar `verified=False`
- Fona process periodiski pārbauda neapstiprinātās transakcijas un pabeidz reģistrāciju/loan piešķiršanu pēc apstiprinājuma
- Frontend poll-ē payment status un parāda lietotājam progress (Verifying payment...)

### Kā palaist fona verifier:

#### Izmantojot systemd service (ieteicams production):

```bash
# Copy service file
sudo cp /opt/projects/bid/deploy/systemd/auction-payment-verifier.service /etc/systemd/system/

# Enable and start
sudo systemctl enable auction-payment-verifier
sudo systemctl start auction-payment-verifier

# Check status
sudo systemctl status auction-payment-verifier

# View logs
sudo journalctl -u auction-payment-verifier -f
```

#### Manuāli:

```bash
# Run once
./venv/bin/python manage.py verify_pending_payments --once

# Run continuously (30s interval)
./venv/bin/python manage.py verify_pending_payments

# Custom interval (60s)
./venv/bin/python manage.py verify_pending_payments --interval=60

# Custom max age (2 hours = 7200s)
./venv/bin/python manage.py verify_pending_payments --max-age=7200
```

### API endpoints:

**GET /payment_status/<signature>/**

Pārbauda transakcijas verifikācijas statusu.

Response piemēri:
```json
// Pending
{
  "status": "pending",
  "created_at": "2025-12-16T19:45:00Z",
  "transaction_type": "registration",
  "message": "Transaction verification in progress"
}

// Verified
{
  "status": "verified",
  "verified_at": "2025-12-16T19:45:30Z",
  "transaction_type": "registration",
  "amount_sol": 0.1,
  "registered": true
}

// Not found
{
  "status": "not_found",
  "message": "No transaction record found"
}
```

---

## 9. Troubleshooting

### Ja rotācija nestrādā:

1. Pārbaudiet, vai ir aktīvas AdminWallet adreses: `/admin/auctions/adminwallet/`
2. Pārbaudiet `WalletRotationPointer` status: `/admin/auctions/walletrotationpointer/`

### Ja simulācija nesolās:

1. Verificējiet, ka `SimulationConfig.enabled = True` izsolei
2. Pārbaudiet, vai ir `SimulationParticipant` ieraksti izsolei
3. Skatiet logus: management command izdrukā katru simulēto likmi

### Ja verifikācija neizdodas:

1. Pārbaudiet Solana RPC savienojumu (devnet: `https://api.devnet.solana.com`)
2. Instalējiet `base58` pakotni: `pip install base58`
3. Apskatiet `PaymentTransaction` admin, lai redzētu vai ir `verified=False` ieraksti
4. Pārbaudiet fona verifier: `sudo systemctl status auction-payment-verifier`
5. Skatiet verifier logus: `sudo journalctl -u auction-payment-verifier -f`

### Ja lietotājs nesaņem apstiprinājumu pēc maksājuma:

1. Pārbaudiet `PaymentTransaction` admin - vai ir pending ieraksts ar šo signature
2. Pārbaudiet fona verifier darbojas: `sudo systemctl status auction-payment-verifier`
3. Manuāli palaidiet verifier: `./venv/bin/python manage.py verify_pending_payments --once`
4. Pārbaudiet transakciju Solana explorer: `https://explorer.solana.com/?cluster=devnet`

---

## 10. Papildu Resursi

- **Solana Docs**: https://docs.solana.com/
- **Django Admin**: https://docs.djangoproject.com/en/stable/ref/contrib/admin/
- **CSV Import Pattern**: Iestrādāts custom admin action ar form upload
- **Solana Explorer (devnet)**: https://explorer.solana.com/?cluster=devnet

---

## Izmaiņu Kopsavilkums

### Pending Transaction Flow:

1. **Frontend**: Phantom wallet paraksta un nosūta transakciju
2. **Backend**: Ja RPC neatgriež tx uzreiz → ieraksta `PaymentTransaction(verified=False)`
3. **Backend**: Atgriež `{status: "pending", signature: "..."}`
4. **Frontend**: Poll-ē `/payment_status/<signature>/` ik pēc 3s (max 60 reizes = 3 min)
5. **Background Service**: `verify_pending_payments` pārbauda pending tx ik pēc 30s
6. **Backend**: Kad tx verified → atzīmē `verified=True` un pabeidz reģistrāciju/loan
7. **Frontend**: Saņem `{status: "verified"}` un reload page

### Drošības Garantijas:

- Signature replay protection (unique constraint)
- On-chain verification ar Solana RPC
- Recipient address matching
- Amount verification
- Pending transactions timeout (default: 1h, configurable)

---

Šī dokumentācija apsedz visus jaunizveidotos admin funkcionalitātes uzlabojumus, drošības verifikācijas mehānismus, un pending transaction handling.
