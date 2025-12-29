from locust import HttpUser, task, between
import random


class AuctionUser(HttpUser):
    wait_time = between(0.5, 2)

    @task(4)
    def wallet_status(self):
        self.client.get('/wallet_status/')

    @task(3)
    def participant_data(self):
        # use auction id 1 by default; adapt via ENV or edit file
        self.client.get('/participant_data/1/')

    @task(1)
    def auction_detail(self):
        self.client.get('/auction/1/')
