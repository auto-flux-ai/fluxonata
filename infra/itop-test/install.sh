#!/usr/bin/env bash
# Installation automatique d'iTop (profil ITIL, données d'exemple) dans le conteneur de test.
set -euo pipefail
cd "$(dirname "$0")"
docker compose exec -T itop bash -c '
  set -e
  cd /var/www/html/setup/unattended-install
  cp xml_setup/itil-fresh-install.xml /tmp/setup.xml
  sed -i "0,/<server><\/server>/s##<server>db</server>#; 0,/<user><\/user>/s##<user>itop</user>#; 0,/<pwd><\/pwd>/s##<pwd>itop-db-test</pwd>#; 0,/<name><\/name>/s##<name>itop</name>#" /tmp/setup.xml
  sed -i "s#<url></url>#<url>http://127.0.0.1:8081/</url>#" /tmp/setup.xml
  # compte administrateur : le premier <user></user> restant, puis le mot de passe et la langue
  sed -i "0,/<user><\/user>/s##<user>admin</user>#; 0,/<pwd><\/pwd>/s##<pwd>admin-itop-Test1</pwd>#; 0,/<language><\/language>/s##<language>FR FR</language>#" /tmp/setup.xml
  sed -i "0,/^  <language><\/language>/s##  <language>FR FR</language>#" /tmp/setup.xml
  chown www-data /tmp/setup.xml
  su -s /bin/bash www-data -c "php unattended-install.php --param-file=/tmp/setup.xml --installation_xml=/var/www/html/datamodels/2.x/installation.xml" 2>&1 | tail -25
'
