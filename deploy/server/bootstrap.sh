#!/usr/bin/env bash
# Préparation du serveur du dev partagé (plan L0.3 et L0.4, tâches T044 et T046).
#
#   sudo bash bootstrap.sh harden                  # SSH par clé, pare-feu, mises à jour, journal
#   sudo bash bootstrap.sh install --domain <nom>  # Docker, restic, utilisateur deploy, /srv/fildeau
#   sudo bash bootstrap.sh files <dossier deploy> [commit]  # fildeau, Compose, Caddy, timers
#   sudo bash bootstrap.sh deploy-key '<clé publique>'      # clé de la CI, limitée à deploy-entry
#   sudo bash bootstrap.sh deploy-key --preprod '<autre clé>'  # seconde clé : deploy-entry --preprod
#   sudo bash bootstrap.sh preprod                 # préproduction : /srv/fildeau-preprod (spec 013)
#
# Fichiers d'exploitation depuis main (docs/operations/runbook.md) :
#   git archive origin/main deploy | ssh <admin> 'd=$(mktemp -d) && tar -xf - -C "$d" &&
#     sudo bash "$d/deploy/server/bootstrap.sh" files "$d/deploy" <commit>; s=$?; find "$d" -delete; exit $s'
#
# Idempotent : se rejoue sans effet de bord. Ne supprime jamais de données et ne
# régénère jamais un secret existant. Aucun hôte, aucune adresse ni aucun secret dans
# ce fichier (dépôt public) : le nom de domaine est passé en argument.
set -euo pipefail

ADMIN_USER="${FILDEAU_ADMIN_USER:-ubuntu}"
DEPLOY_USER="deploy"
ROOT_DIR="/srv/fildeau"
# Préproduction (spec 013) : seconde instance, données fictives, mêmes fichiers d'exploitation.
PREPROD_DIR="/srv/fildeau-preprod"
PREPROD_PROJECT="fildeau-preprod"
# Utilisateurs des images : postgres (image officielle) et application (Dockerfile).
POSTGRES_UID=999
APP_UID=10001
# Empreinte de la clé de signature du dépôt officiel Docker.
DOCKER_KEY_FINGERPRINT="9DC858229FC7DD38854AE2D88D81803C0EBFCD88"

log() { printf '%s\n' "$*"; }
die() {
    printf 'ERREUR : %s\n' "$*" >&2
    exit 1
}

# write_file <mode> <chemin> : écrit l'entrée standard si le contenu change.
# Retourne 0 si le fichier a été écrit, 1 s'il était déjà à jour.
write_file() {
    local mode="$1" path="$2" tmp
    tmp="$(mktemp)"
    cat >"$tmp"
    if [ -f "$path" ] && cmp -s "$tmp" "$path"; then
        rm -f "$tmp"
        return 1
    fi
    install -D -m "$mode" -o root -g root "$tmp" "$path"
    rm -f "$tmp"
    log "écrit : $path"
}

apt_install() {
    DEBIAN_FRONTEND=noninteractive apt-get install -y -q --no-install-recommends "$@" >/dev/null
}

# --- Durcissement (T044) ------------------------------------------------------------

harden_ssh() {
    local conf=/etc/ssh/sshd_config.d/10-fildeau.conf backup
    id "$ADMIN_USER" >/dev/null 2>&1 || die "compte $ADMIN_USER absent"
    [ -s "/home/$ADMIN_USER/.ssh/authorized_keys" ] \
        || die "aucune clé SSH pour $ADMIN_USER : l'accès par mot de passe reste ouvert"
    backup="$(mktemp)"
    if [ -f "$conf" ]; then cp -p "$conf" "$backup"; else rm -f "$backup"; fi
    # Lu avant 50-cloud-init.conf : sshd retient la première valeur rencontrée.
    if write_file 0644 "$conf" <<EOF; then
# Géré par deploy/server/bootstrap.sh (Fildeau) : clé seulement, pas de root.
PubkeyAuthentication yes
PasswordAuthentication no
KbdInteractiveAuthentication no
PermitEmptyPasswords no
PermitRootLogin no
AllowUsers $ADMIN_USER $DEPLOY_USER
MaxAuthTries 3
X11Forwarding no
AllowAgentForwarding no
EOF
        mkdir -p /run/sshd
        if ! sshd -t; then
            if [ -f "$backup" ]; then mv "$backup" "$conf"; else rm -f "$conf"; fi
            die "configuration SSH refusée par sshd -t : état précédent remis"
        fi
        systemctl reload ssh
    fi
    rm -f "$backup"
}

harden_firewall() {
    ufw default deny incoming >/dev/null
    ufw default allow outgoing >/dev/null
    ufw limit 22/tcp comment 'SSH (limite)' >/dev/null
    ufw allow 80/tcp comment 'HTTP (Caddy)' >/dev/null
    ufw allow 443/tcp comment 'HTTPS (Caddy)' >/dev/null
    ufw allow 443/udp comment 'HTTP/3 (Caddy)' >/dev/null
    ufw --force enable >/dev/null
    # Docker contourne ufw pour les ports publiés : seul Caddy publie 80 et 443 (compose).
}

harden_updates() {
    write_file 0644 /etc/apt/apt.conf.d/20auto-upgrades <<'EOF' || true
APT::Periodic::Update-Package-Lists "1";
APT::Periodic::Unattended-Upgrade "1";
EOF
    # Sécurité Ubuntu (configuration par défaut du paquet) et dépôt officiel Docker (revue D12).
    write_file 0644 /etc/apt/apt.conf.d/52fildeau-unattended-upgrades <<'EOF' || true
// Géré par deploy/server/bootstrap.sh (Fildeau).
Unattended-Upgrade::Origins-Pattern {
    "origin=Docker,label=Docker CE,codename=${distro_codename}";
};
Unattended-Upgrade::Automatic-Reboot "true";
Unattended-Upgrade::Automatic-Reboot-WithUsers "true";
Unattended-Upgrade::Automatic-Reboot-Time "04:30";
Unattended-Upgrade::Remove-Unused-Kernel-Packages "true";
EOF
    # Fenêtre nocturne, après la sauvegarde (02:30) et le test de restauration (dimanche 03:30).
    if write_file 0644 /etc/systemd/system/apt-daily-upgrade.timer.d/10-fildeau.conf <<'EOF'; then
[Timer]
OnCalendar=
OnCalendar=*-*-* 04:00
RandomizedDelaySec=10m
EOF
        systemctl daemon-reload
        systemctl restart apt-daily-upgrade.timer
    fi
}

harden_journal() {
    mkdir -p /var/log/journal
    if write_file 0644 /etc/systemd/journald.conf.d/10-fildeau.conf <<'EOF'; then
[Journal]
Storage=persistent
SystemMaxUse=1G
EOF
        systemctl restart systemd-journald
    fi
}

harden() {
    apt-get update -q >/dev/null
    apt_install openssh-server ufw unattended-upgrades
    timedatectl set-timezone Europe/Zurich
    harden_ssh
    harden_firewall
    harden_updates
    harden_journal
    log "RESULT harden ok"
}

# --- Installation (T046) ------------------------------------------------------------

install_docker() {
    local keyring=/etc/apt/keyrings/docker.asc tmp codename fingerprints
    install -m 0755 -d /etc/apt/keyrings
    if [ ! -s "$keyring" ]; then
        tmp="$(mktemp)"
        curl -fsSL https://download.docker.com/linux/ubuntu/gpg -o "$tmp"
        fingerprints="$(gpg --show-keys --with-colons "$tmp")"
        grep -q "^fpr:*:${DOCKER_KEY_FINGERPRINT}:" <<<"$fingerprints" \
            || die "clé du dépôt Docker inattendue"
        install -m 0644 "$tmp" "$keyring"
        rm -f "$tmp"
    fi
    # shellcheck source=/dev/null
    codename="$(. /etc/os-release && printf '%s' "${UBUNTU_CODENAME:-$VERSION_CODENAME}")"
    write_file 0644 /etc/apt/sources.list.d/docker.sources <<EOF || true
Types: deb
URIs: https://download.docker.com/linux/ubuntu
Suites: $codename
Components: stable
Architectures: $(dpkg --print-architecture)
Signed-By: $keyring
EOF
    apt-get update -q >/dev/null
    apt_install docker-ce docker-ce-cli containerd.io docker-buildx-plugin docker-compose-plugin
    # live-restore : les conteneurs continuent pendant une mise à jour de Docker.
    if write_file 0644 /etc/docker/daemon.json <<'EOF'; then
{
  "live-restore": true,
  "log-driver": "local",
  "log-opts": { "max-size": "10m", "max-file": "5" }
}
EOF
        systemctl restart docker
    fi
    systemctl enable --now docker >/dev/null 2>&1
}

check_tools() {
    python3 -c 'import sys; sys.exit(0 if sys.version_info >= (3, 12) else 1)' \
        || die "Python 3.12 ou plus récent est requis (commande fildeau)"
    command -v restic >/dev/null || die "restic absent"
}

create_deploy_user() {
    if ! id "$DEPLOY_USER" >/dev/null 2>&1; then
        # Sans mot de passe ni sudo ; shell nécessaire à la commande forcée SSH (deploy-entry).
        useradd --create-home --shell /bin/bash --user-group "$DEPLOY_USER"
        log "utilisateur créé : $DEPLOY_USER"
    fi
    usermod -aG docker "$DEPLOY_USER"
    install -d -m 0700 -o "$DEPLOY_USER" -g "$DEPLOY_USER" "/home/$DEPLOY_USER/.ssh"
}

# make_dir <mode> <propriétaire:groupe> <chemin> : crée ou corrige, sans toucher au contenu.
# chown accepte un identifiant numérique sans compte local (utilisateurs des images).
make_dir() {
    mkdir -p "$3"
    chown "$2" "$3"
    chmod "$1" "$3"
}

# instance_tree <racine> : dossiers d'une instance (production ou préproduction), sans bin/ ni
# deploy/ (une seule copie, celle de la production).
instance_tree() {
    local root="$1" dir
    make_dir 0750 "$DEPLOY_USER:$DEPLOY_USER" "$root"
    for dir in state state/switch restore-test; do
        make_dir 0750 "$DEPLOY_USER:$DEPLOY_USER" "$root/$dir"
    done
    make_dir 0700 "$DEPLOY_USER:$DEPLOY_USER" "$root/config"
    make_dir 0700 "$DEPLOY_USER:$DEPLOY_USER" "$root/backups"
    make_dir 0750 "$DEPLOY_USER:$DEPLOY_USER" "$root/data"
    # Données en montages de l'hôte (contracts/ops.md), jamais en volumes Docker.
    make_dir 0700 "$POSTGRES_UID:$POSTGRES_UID" "$root/data/postgres"
    # Fichiers joints : écrits par l'application, lisibles par deploy pour la sauvegarde.
    make_dir 2750 "$APP_UID:$DEPLOY_USER" "$root/data/media"
    # Certificats et configuration de Caddy (image officielle, root) : /data et /config.
    for dir in caddy caddy/data caddy/config; do
        make_dir 0700 root:root "$root/data/$dir"
    done
}

create_tree() {
    instance_tree "$ROOT_DIR"
    # Commande et fichiers d'exploitation : lus par deploy, modifiés par root seulement.
    for dir in bin deploy; do
        make_dir 0750 "root:$DEPLOY_USER" "$ROOT_DIR/$dir"
    done
    if [ ! -f "$ROOT_DIR/PROTECTED_DATA" ]; then
        printf '%s\n' "Données réelles : jamais de remise à zéro (AGENTS.md, FR-018)." \
            >"$ROOT_DIR/PROTECTED_DATA"
        chmod 0644 "$ROOT_DIR/PROTECTED_DATA"
        log "marqueur posé : $ROOT_DIR/PROTECTED_DATA"
    fi
}

new_secret() {
    python3 -c 'import secrets; print(secrets.token_urlsafe(48))'
}

# Secrets générés sur place, jamais affichés ni régénérés s'ils existent déjà.
create_secrets() {
    local domain="$1" env_file="$ROOT_DIR/config/.env" pw_file="$ROOT_DIR/config/restic-password"
    (
        umask 077
        [ -f "$env_file" ] || : >"$env_file"
        if ! grep -q '^FILDEAU_DOMAIN=' "$env_file"; then
            [ -n "$domain" ] || die "--domain requis à la première installation"
            printf 'FILDEAU_DOMAIN=%s\n' "$domain" >>"$env_file"
        fi
        for key in DJANGO_SECRET_KEY POSTGRES_PASSWORD FILDEAU_APP_DB_PASSWORD; do
            if ! grep -q "^${key}=" "$env_file"; then
                printf '%s=%s\n' "$key" "$(new_secret)" >>"$env_file"
                log "secret généré : $key"
            fi
        done
        if [ ! -s "$pw_file" ]; then
            new_secret >"$pw_file"
            log "secret généré : mot de passe restic"
        fi
    )
    chown "$DEPLOY_USER:$DEPLOY_USER" "$env_file" "$pw_file"
    chmod 0600 "$env_file" "$pw_file"
}

# init_restic [racine] : dépôt local des sauvegardes de l'instance (production par défaut).
init_restic() {
    local root="${1:-$ROOT_DIR}"
    local repo="$root/backups/restic"
    if [ ! -f "$repo/config" ]; then
        sudo -u "$DEPLOY_USER" restic init --repo "$repo" \
            --password-file "$root/config/restic-password" >/dev/null
        log "dépôt restic créé : $repo"
    fi
}

install_server() {
    local domain=""
    while [ $# -gt 0 ]; do
        case "$1" in
            --domain)
                [ $# -ge 2 ] || die "--domain attend un nom"
                domain="$2"
                shift 2
                ;;
            *) die "option inconnue : $1" ;;
        esac
    done
    if [ -n "$domain" ] && ! [[ $domain =~ ^[a-z0-9]([a-z0-9.-]*[a-z0-9])?$ ]]; then
        die "nom de domaine non valide"
    fi
    apt-get update -q >/dev/null
    apt_install ca-certificates curl gnupg restic python3
    check_tools
    install_docker
    create_deploy_user
    create_tree
    create_secrets "$domain"
    init_restic
    log "RESULT install ok"
}

# --- Fichiers d'exploitation et clé de la CI (T059) ----------------------------------

# copy_file <mode> <propriétaire:groupe> <source> <cible> : remplace la cible d'un coup si
# le contenu change. Retourne 0 si la cible a été remplacée, 1 si elle était à jour.
copy_file() {
    local mode="$1" owner="$2" src="$3" dest="$4"
    if [ -f "$dest" ] && cmp -s "$src" "$dest"; then
        chown "$owner" "$dest"
        chmod "$mode" "$dest"
        return 1
    fi
    cp "$src" "$dest.new"
    chown "$owner" "$dest.new"
    chmod "$mode" "$dest.new"
    mv -f "$dest.new" "$dest"
    log "installé : $dest"
}

# Docker Compose 2.24 ou plus récent : env_file facultatif (required: false) de compose.yaml.
compose_supports_optional_env_file() {
    local version
    version="$(docker compose version --short 2>/dev/null)" || return 1
    [[ $version =~ ^v?([0-9]+)\.([0-9]+) ]] || return 1
    (( BASH_REMATCH[1] > 2 || (BASH_REMATCH[1] == 2 && BASH_REMATCH[2] >= 24) ))
}

# files <dossier deploy> [commit] : commande fildeau, deploy-entry, Compose, Caddy et timers,
# depuis un export de main (git archive). Ne touche ni aux données, ni aux secrets.
install_files() {
    local src="${1:-}" revision="${2:-}" changed=0 file
    if [ -z "$src" ] || [ ! -f "$src/compose.yaml" ] || [ ! -f "$src/bin/fildeau.py" ]; then
        die "usage : bootstrap.sh files <dossier deploy> [commit]"
    fi
    if [ -n "$revision" ] && ! [[ $revision =~ ^[0-9a-f]{40}$ ]]; then
        die "commit non valide (40 caractères hexadécimaux)"
    fi
    if ! id "$DEPLOY_USER" >/dev/null 2>&1 || [ ! -f "$ROOT_DIR/PROTECTED_DATA" ]; then
        die "lancer d'abord : bootstrap.sh install --domain <nom>"
    fi
    # compose.yaml lit config/push.env s'il existe (required: false, spec 004) : Docker Compose
    # 2.24 ou plus récent, sinon chaque commande docker compose échouerait. Rien n'est installé.
    compose_supports_optional_env_file \
        || die "Docker Compose 2.24 ou plus récent attendu : mettre Docker à jour d'abord (runbook)"
    make_dir 0750 "root:$DEPLOY_USER" "$ROOT_DIR/bin"
    make_dir 0750 "root:$DEPLOY_USER" "$ROOT_DIR/deploy"
    # Caddyfile et page de maintenance : un dossier monté dans Caddy (rechargement sans
    # redémarrage). Aiguillage de la bascule, écrit par fildeau et lu par Caddy (D-071).
    make_dir 0750 "root:$DEPLOY_USER" "$ROOT_DIR/deploy/caddy"
    make_dir 0750 "$DEPLOY_USER:$DEPLOY_USER" "$ROOT_DIR/state/switch"
    # Lu par l'image postgres (utilisateur postgres) à l'initialisation de la base.
    make_dir 0755 root:root "$ROOT_DIR/deploy/db-init"
    copy_file 0750 "root:$DEPLOY_USER" "$src/bin/fildeau.py" "$ROOT_DIR/bin/fildeau" || true
    copy_file 0750 "root:$DEPLOY_USER" "$src/bin/deploy_entry.py" "$ROOT_DIR/bin/deploy-entry" \
        || true
    copy_file 0640 "root:$DEPLOY_USER" "$src/compose.yaml" "$ROOT_DIR/deploy/compose.yaml" || true
    for file in Caddyfile maintenance.html; do
        if copy_file 0640 "root:$DEPLOY_USER" "$src/caddy/$file" "$ROOT_DIR/deploy/caddy/$file"; then
            log "Caddy : recharger sa configuration (runbook, « Modifier Caddy »)"
        fi
    done
    for file in "$src"/db-init/*.sh; do
        copy_file 0755 root:root "$file" "$ROOT_DIR/deploy/db-init/${file##*/}" || true
    done
    for file in "$src"/systemd/*.service "$src"/systemd/*.timer; do
        if copy_file 0644 root:root "$file" "/etc/systemd/system/${file##*/}"; then
            changed=1
        fi
    done
    if [ "$changed" -eq 1 ]; then
        systemctl daemon-reload
    fi
    # Relève des bons (spec 009) : le minuteur tourne, mais rien ne se lance sans
    # config/intake.env (fildeau intake-setup). Notifications (spec 004) : passe chaque minute.
    # Entretiens périodiques (lot F14) : passage chaque jour à 07:00. bexio (lot F13) : relecture
    # chaque jour à 05:30, sans effet tant que config/bexio.env n'est pas posé.
    systemctl enable --now --quiet fildeau-backup.timer fildeau-restore-test.timer \
        fildeau-intake.timer fildeau-notifications.timer fildeau-recurring.timer \
        fildeau-bexio.timer
    # Surveillance (FR-054) : relancée pour prendre la nouvelle commande fildeau.
    systemctl enable --quiet fildeau-watch.service
    systemctl restart fildeau-watch.service
    if [ -n "$revision" ]; then
        printf '%s\n' "$revision" >"$ROOT_DIR/deploy/REVISION"
        chmod 0644 "$ROOT_DIR/deploy/REVISION"
    fi
    sudo -u "$DEPLOY_USER" "$ROOT_DIR/bin/fildeau" --help >/dev/null \
        || die "commande fildeau inutilisable"
    log "RESULT files ok ${revision:-sans-commit}"
}

# deploy-key [--preprod] '<clé publique ed25519>' : une clé par instance, seules clés de deploy,
# limitées à deploy-entry (D-019) ; la seconde, à deploy-entry --preprod (spec 013). Les clés
# privées restent dans les secrets des environnements GitHub dev-partage et preprod.
valid_deploy_key() {
    [[ ${1:-} =~ ^ssh-ed25519\ [A-Za-z0-9+/]{68}(\ [A-Za-z0-9._@-]{1,64})?$ ]]
}

# authorized_keys_content <fichier actuel> <option : vide ou --preprod> <clé> : nouveau contenu,
# la ligne de l'autre instance gardée, celle de cette instance remplacée ; production d'abord.
# Refus, rien n'est écrit : toute autre ligne (non vide), ou une ligne d'instance en double
# (sinon une ligne de la production abîmée, fin de ligne Windows ou commentaire de deux mots,
# disparaîtrait sans bruit et la mise en ligne échouerait jusqu'à une nouvelle paire de clés) ;
# les deux instances avec la même clé (sshd prend la première ligne qui correspond, la
# préproduction viserait la production).
authorized_keys_content() {
    local current="$1" option="$2" key="$3" line other unknown=0
    local production="restrict,command=\"$ROOT_DIR/bin/deploy-entry\" "
    local preprod="restrict,command=\"$ROOT_DIR/bin/deploy-entry --preprod\" "
    local production_line="" preprod_line=""
    if [ -f "$current" ]; then
        while IFS= read -r line || [ -n "$line" ]; do
            if [ -z "$line" ]; then
                continue
            elif [ -z "$production_line" ] && [[ $line == "$production"* ]] \
                && valid_deploy_key "${line#"$production"}"; then
                production_line="$line"
            elif [ -z "$preprod_line" ] && [[ $line == "$preprod"* ]] \
                && valid_deploy_key "${line#"$preprod"}"; then
                preprod_line="$line"
            else
                unknown=$((unknown + 1))
            fi
        done <"$current"
    fi
    if [ "$unknown" -gt 0 ]; then
        printf 'ERREUR : %s ligne(s) non reconnue(s) ou en double dans %s : %s\n' \
            "$unknown" "$current" "rien n'est écrit, les vérifier à la main" >&2
        return 1
    fi
    if [ "$option" = "--preprod" ]; then
        other="${production_line#"$production"}"
        preprod_line="$preprod$key"
    else
        other="${preprod_line#"$preprod"}"
        production_line="$production$key"
    fi
    if [ -n "$other" ] && [ "$(cut -d' ' -f2 <<<"$other")" = "$(cut -d' ' -f2 <<<"$key")" ]; then
        printf 'ERREUR : %s\n' "clé déjà donnée à l'autre instance : une clé par instance" >&2
        return 1
    fi
    [ -z "$production_line" ] || printf '%s\n' "$production_line"
    [ -z "$preprod_line" ] || printf '%s\n' "$preprod_line"
}

install_deploy_key() {
    local option="" key content home
    if [ "${1:-}" = "--preprod" ]; then
        option="--preprod"
        shift
    fi
    key="${1:-}"
    { [ $# -eq 1 ] && valid_deploy_key "$key"; } \
        || die "usage : bootstrap.sh deploy-key [--preprod] 'ssh-ed25519 AAAA… commentaire'"
    [ -x "$ROOT_DIR/bin/deploy-entry" ] \
        || die "lancer d'abord : bootstrap.sh files <dossier deploy> [commit]"
    home="$(getent passwd "$DEPLOY_USER" | cut -d: -f6)"
    # Contenu calculé d'abord : rien n'est écrit si l'autre instance a déjà cette clé.
    content="$(authorized_keys_content "$home/.ssh/authorized_keys" "$option" "$key")" \
        || die "clé non installée"
    # Fichier modifiable par root seulement ; restrict : ni terminal, ni redirection.
    printf '%s\n' "$content" | write_file 0644 "$home/.ssh/authorized_keys" || true
    log "RESULT deploy-key ok${option:+ preprod}"
}

# --- Préproduction (spec 013) ----------------------------------------------------------------

# Version du démon Docker : 28 ou plus, qui protège un port publié sur 127.0.0.1 par ses
# règles iptables (table raw), sans l'option qui les retire (research.md R3, TM-043).
docker_server_version() {
    docker version --format '{{.Server.Version}}'
}

docker_daemon_environment() {
    local pid
    pid="$(pidof dockerd)" || return 0
    tr '\0' '\n' <"/proc/${pid%% *}/environ"
}

check_docker_for_preprod() {
    local version
    version="$(docker_server_version 2>/dev/null)" || die "Docker ne répond pas"
    if ! [[ ${version%%.*} =~ ^[0-9]+$ ]] || [ "${version%%.*}" -lt 28 ]; then
        die "Docker ${version:-inconnu} : 28 ou plus requis (mise à jour hors des heures de travail)"
    fi
    # Sans tube : avec pipefail, grep -q qui s'arrête tôt ferait échouer tr (SIGPIPE), et le
    # contrôle passerait à tort (SC2337).
    if grep -q '^DOCKER_INSECURE_NO_IPTABLES_RAW=' < <(docker_daemon_environment); then
        die "DOCKER_INSECURE_NO_IPTABLES_RAW posée : le port local de la préproduction serait joignable"
    fi
}

new_totp_secret() {
    python3 -c 'import base64, secrets; print(base64.b32encode(secrets.token_bytes(20)).decode())'
}

# append_missing <fichier> <clé> <valeur> : ajoute la clé si elle manque, sans toucher aux autres.
append_missing() {
    grep -q "^$2=" "$1" || printf '%s=%s\n' "$2" "$3" >>"$1"
}

# Réglages et secrets de la préproduction (data-model.md) : écrits une fois, jamais régénérés
# ni affichés. Une valeur présente est gardée, comme le mode de la base changé ensuite par
# fildeau --preprod db-mode (ses clés ne sont posées qu'avec lui).
create_preprod_settings() {
    local env_file="$PREPROD_DIR/config/.env" demo_file="$PREPROD_DIR/config/demo.env"
    local pw_file="$PREPROD_DIR/config/restic-password" key
    (
        umask 077
        touch "$env_file" "$demo_file"
        append_missing "$env_file" FILDEAU_DOMAIN ":80"
        append_missing "$env_file" COMPOSE_PROJECT_NAME "$PREPROD_PROJECT"
        append_missing "$env_file" FILDEAU_ROOT "$PREPROD_DIR"
        append_missing "$env_file" FILDEAU_HTTP_PUBLISH "127.0.0.1:8798"
        append_missing "$env_file" FILDEAU_HTTPS_PUBLISH "127.0.0.1:8799"
        append_missing "$env_file" FILDEAU_APP_MEM_LIMIT "768m"
        append_missing "$env_file" FILDEAU_DB_MEM_LIMIT "512m"
        append_missing "$env_file" FILDEAU_ALLOWED_HOSTS "localhost"
        append_missing "$env_file" FILDEAU_CSRF_TRUSTED_ORIGINS ""
        # Réseau partagé avec le Caddy de la production, qui le crée (D-862).
        append_missing "$env_file" FILDEAU_EDGE_ALIAS "preprod"
        append_missing "$env_file" FILDEAU_EDGE_EXTERNAL "true"
        append_missing "$env_file" FILDEAU_TRUSTED_PROXIES "private_ranges"
        for key in DJANGO_SECRET_KEY POSTGRES_PASSWORD FILDEAU_APP_DB_PASSWORD; do
            if ! grep -q "^${key}=" "$env_file"; then
                append_missing "$env_file" "$key" "$(new_secret)"
                log "secret généré : $key"
            fi
        done
        if ! grep -q '^FILDEAU_DB_MODE=' "$env_file"; then
            append_missing "$env_file" FILDEAU_DB_MODE protected
            append_missing "$env_file" FILDEAU_DB_RUNTIME_USER fildeau_runtime
            if ! grep -q '^FILDEAU_DB_RUNTIME_PASSWORD=' "$env_file"; then
                append_missing "$env_file" FILDEAU_DB_RUNTIME_PASSWORD "$(new_secret)"
                log "secret généré : FILDEAU_DB_RUNTIME_PASSWORD"
            fi
        fi
        if ! grep -q '^FILDEAU_DEMO_PASSWORD=' "$demo_file"; then
            append_missing "$demo_file" FILDEAU_DEMO_PASSWORD "$(new_secret)"
            log "secret généré : FILDEAU_DEMO_PASSWORD"
        fi
        for key in FILDEAU_DEMO_TOTP_DIRECTION FILDEAU_DEMO_TOTP_BUREAU; do
            if ! grep -q "^${key}=" "$demo_file"; then
                append_missing "$demo_file" "$key" "$(new_totp_secret)"
                log "secret généré : $key"
            fi
        done
        if [ ! -s "$pw_file" ]; then
            new_secret >"$pw_file"
            log "secret généré : mot de passe restic"
        fi
    )
    chown "$DEPLOY_USER:$DEPLOY_USER" "$env_file" "$demo_file" "$pw_file"
    chmod 0600 "$env_file" "$demo_file" "$pw_file"
}

# preprod : seconde instance sur ce serveur (D-240), données fictives seulement, sans minuterie,
# sans copie hors du serveur ni surveillance ; commande et fichiers d'exploitation de la
# production (fildeau --preprod). Idempotent ; ne touche jamais à /srv/fildeau.
install_preprod() {
    [ $# -eq 0 ] || die "usage : bootstrap.sh preprod (sans argument)"
    [ -x "$ROOT_DIR/bin/fildeau" ] || die "lancer d'abord : bootstrap.sh install, puis files"
    id "$DEPLOY_USER" >/dev/null 2>&1 || die "utilisateur $DEPLOY_USER absent : bootstrap.sh install"
    [ ! -e "$PREPROD_DIR/PROTECTED_DATA" ] \
        || die "$PREPROD_DIR/PROTECTED_DATA présente : données réelles, préproduction refusée"
    check_docker_for_preprod
    instance_tree "$PREPROD_DIR"
    if [ ! -f "$PREPROD_DIR/FICTITIOUS_DATA" ]; then
        printf '%s\n' "Données fictives seulement : préproduction (spec 013)." \
            >"$PREPROD_DIR/FICTITIOUS_DATA"
        chmod 0644 "$PREPROD_DIR/FICTITIOUS_DATA"
        log "marqueur posé : $PREPROD_DIR/FICTITIOUS_DATA"
    fi
    create_preprod_settings
    init_restic "$PREPROD_DIR"
    log "RESULT preprod ok"
}

main() {
    [ "$(id -u)" -eq 0 ] || die "à lancer avec sudo"
    case "${1:-}" in
        harden) harden ;;
        install)
            shift
            install_server "$@"
            ;;
        files)
            shift
            install_files "$@"
            ;;
        deploy-key)
            shift
            install_deploy_key "$@"
            ;;
        preprod)
            shift
            install_preprod "$@"
            ;;
        *)
            die "usage : bootstrap.sh harden | install --domain <nom> | files <dossier deploy> [commit] | deploy-key [--preprod] '<clé publique>' | preprod"
            ;;
    esac
}

# Chargé par les tests (source) : fonctions seulement, main n'est pas lancé.
if [ "${BASH_SOURCE[0]}" = "$0" ]; then
    main "$@"
fi
