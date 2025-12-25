Deployment notes

1. DNS
   - Point `bidadmin.bidsolana.xyz` and `bid.bidsolana.xyz` to your server IP.

2. SSL (Let's Encrypt)
   - Install certbot and obtain certs for both domains:
     sudo certbot certonly --nginx -d bidadmin.bidsolana.xyz -d bid.bidsolana.xyz

3. Nginx
   - Place `bidadmin.bidsolana.xyz.conf` and `bid.bidsolana.xyz.conf` into `/etc/nginx/sites-available/` and symlink to `sites-enabled`.
   - Restart nginx.

4. Django settings
   - Confirm `ALLOWED_HOSTS` and `CSRF_TRUSTED_ORIGINS` contain both domains (already set).
   - Ensure `SECURE_SSL_REDIRECT`, `SESSION_COOKIE_SECURE`, and `CSRF_COOKIE_SECURE` are enabled (already set).
   - Ensure `SESSION_COOKIE_DOMAIN` is NOT set so cookies are host-only.

5. Behavior
   - Admin panel will be accessible at https://bidadmin.bidsolana.xyz/admin/
   - Auctions UI stays on https://bid.bidsolana.xyz/
   - Wallet login uses session cookies and is host-only; admin login uses Django auth on admin subdomain—sessions won't conflict.
