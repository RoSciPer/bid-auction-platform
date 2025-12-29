# Load testing and local test instructions

This file explains how to run the provided `locustfile.py` and use the `docker-compose` stack for load testing.

1) Start the local stack (Postgres, Redis, web, worker, beat, locust)

```bash
docker-compose up --build
```

2) Run migrations and create superuser (in a separate terminal):

```bash
docker-compose exec web python manage.py migrate
docker-compose exec web python manage.py createsuperuser
```

3) Open Locust UI

Locust UI will be available at http://localhost:8089

Suggested test scenarios to reach target user counts in a 10-minute window:

- 100 users over 10 minutes: spawn rate 2 users/sec, total users 100
- 500 users over 10 minutes: spawn rate 8–10 users/sec, total users 500
- 1000 users over 10 minutes: spawn rate 16–20 users/sec, total users 1000

Start a test in Locust with the desired total users and spawn rate.

Notes:
- The provided `locustfile.py` performs only read requests (wallet_status, participant_data, auction detail). For write operations, extend Locust tasks carefully.
- Monitor `web`, `worker`, and `db` logs during load testing. Tune `worker` concurrency and app instance counts accordingly.
