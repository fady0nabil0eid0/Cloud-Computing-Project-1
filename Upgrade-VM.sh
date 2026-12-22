#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")"
root=/opt/course-notice-board
test -f "$root/app/app.py"
sudo -v
stamp=$(date +%Y%m%d-%H%M%S)
umask 077
backup=$(mktemp -d "$HOME/noticeboard-$stamp-XXXX")
echo "Backup directory $backup"
sudo -u postgres pg_dump -Fc noticeboard > "$backup/noticeboard.dump"
sudo -u postgres pg_restore -l < "$backup/noticeboard.dump" >/dev/null
sudo cp -a "$root/app" "$backup/app"
if ! sudo -u postgres psql -At -d postgres -c "SELECT datname FROM pg_database WHERE datname='noticeboard_hybrid'" | grep -qx noticeboard_hybrid; then
  sudo -u postgres createdb -O nb_user noticeboard_hybrid
  sudo -u postgres pg_restore -1 --no-owner --no-acl --role=nb_user -d noticeboard_hybrid < "$backup/noticeboard.dump"
  sudo -u postgres psql -v ON_ERROR_STOP=1 -d noticeboard_hybrid -c 'UPDATE users SET session_hash=NULL,expires_at=NULL;'
fi
sudo -u postgres psql -d noticeboard_hybrid -v ON_ERROR_STOP=1 -c 'SELECT count(*) AS accounts FROM users; SELECT count(*) AS notices FROM announcements;'
files=(app.py templates/index.html schema.sql)
restore_app() {
  for f in "${files[@]}"; do sudo cp -a "$backup/app/$f" "$root/app/$f"; done
  sudo systemctl restart noticeboard
}
trap restore_app ERR
for f in "${files[@]}"; do sudo install -m 644 "app/$f" "$root/app/$f"; done
sudo systemctl restart noticeboard
curl --retry 8 --retry-delay 1 --retry-connrefused -fsS http://127.0.0.1/health | grep -F v4
trap - ERR
echo 'VM ready. Switch Hybrid from Windows only after checking the database copy.'
