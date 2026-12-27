#!/bin/bash
# Airthings Bridge Wi-Fi watchdog: reconnects the Wi-Fi when the router
# (default gateway) no longer answers. Run by
# airthings_bridge_wifi_watchdog.service as root, silent while all is well.
#
# After a failed handshake, NetworkManager asks for a new password. A headless
# system has no agent to answer, so it gives up on the connection ("no-secrets")
# and doesn't retry: the system stays offline until it is restarted.
#
# Actions, repeated every 5 failed checks in a row until the router answers:
# 2nd failed check: activate the Wi-Fi connection again;
# 5th failed check: restart NetworkManager, which drops all its blocked connections.

state_dir=${RUNTIME_DIRECTORY:-/run/airthings_bridge_wifi_watchdog}
state=$state_dir/failures
mkdir -p "$state_dir"

read -r _ _ gateway _ < <(ip -4 route show default)
failures=0
[ -r "$state" ] && read -r failures < "$state"
[[ $failures =~ ^[0-9]+$ ]] || failures=0

if [ -n "$gateway" ] && ping -n -c 2 -W 2 "$gateway" > /dev/null; then
    [ "$failures" -gt 0 ] &&
        echo "<5>Router $gateway reachable again after $failures failed check(s)"
    echo 0 > "$state"
    exit 0
fi

failures=$((failures + 1))
echo "$failures" > "$state"
echo "<4>Router ${gateway:-unknown (no default route)} not reachable: $failures failed check(s)"

case $((failures % 5)) in
    2)
        uuid=$(nmcli -t -f UUID,TYPE connection show | awk -F: '$2 == "802-11-wireless" {print $1; exit}')
        if [ -n "$uuid" ]; then
            echo "<4>Activating the Wi-Fi connection $uuid"
            nmcli --wait 30 connection up uuid "$uuid" || echo "<4>Activation failed"
        else
            echo "<4>No Wi-Fi connection found"
        fi
        ;;
    0)
        echo "<4>Restarting NetworkManager"
        systemctl restart NetworkManager || echo "<4>Restart failed"
        ;;
esac
exit 0
