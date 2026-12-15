#!/bin/bash
# Airthings Bridge diagnostics: prints one line with the state of the system,
# the network and the bridge. Run by airthings_bridge_diag.service, which
# writes the line to the journal.

read -r up _ < /proc/uptime
read -r load _ < /proc/loadavg
line="up=$((${up%.*} / 3600))h$((${up%.*} / 60 % 60))m load=$load"
line+=$(awk '/^MemTotal/ {t = $2} /^MemAvailable/ {a = $2}
             /^SwapTotal/ {st = $2} /^SwapFree/ {sf = $2}
             END {printf " mem=%d/%dM swap=%dM", (t - a) / 1024, t / 1024, (st - sf) / 1024}' \
        /proc/meminfo)
line+=$(awk '{printf " temp=%.1fC", $1 / 1000}' /sys/class/thermal/thermal_zone0/temp)
throttled=$(timeout 5 vcgencmd get_throttled 2>/dev/null) && line+=" $throttled"
line+=" disk=$(df --output=pcent / | tr -dc '0-9')%"

read -r _ _ gw _ dev _ < <(ip -4 route show default)
if [ -n "$gw" ]; then
    rtt=$(ping -n -c 1 -W 2 "$gw" | sed -n 's/.*time=\([0-9.]*\) ms/\1ms/p')
    line+=" route=$dev gw_ping=${rtt:-failed}"
else
    line+=" route=none"
fi
line+=$(timeout 5 nmcli -t -f DEVICE,TYPE,STATE device 2>/dev/null |
        awk -F: '$2 == "wifi" {printf " %s=%s", $1, $3}')
line+=$(timeout 5 nmcli -t -e no -f IN-USE,BSSID,CHAN,RATE device wifi list --rescan no \
            2>/dev/null |
        awk -F: '$1 == "*" {sub(/ Mbit\/s/, "M", $9)
                            printf " ap=%s:%s:%s:%s:%s:%s ch=%s rate=%s",
                                   $2, $3, $4, $5, $6, $7, $8, $9}')
line+=$(awk 'NR > 2 {printf " signal=%ddBm", $4}' /proc/net/wireless)
bt=$(timeout 5 bluetoothctl show 2>/dev/null | awk '/Powered:/ {print $2}')
line+=" bt_powered=${bt:-unknown}"

while IFS== read -r key value; do
    declare "$key=$value"
done < <(systemctl show airthings_bridge -p ActiveState -p NRestarts -p CPUUsageNSec)
[[ $CPUUsageNSec =~ ^[0-9]+$ ]] || CPUUsageNSec=0
line+=" bridge=$ActiveState restarts=$NRestarts cpu=$((CPUUsageNSec / 1000000000))s"
pids=$(paste -sd, /sys/fs/cgroup/system.slice/airthings_bridge.service/cgroup.procs 2>/dev/null)
[ -n "$pids" ] && line+=$(ps -o comm=,rss= -p "$pids" |
        awk '{rss[$1] += $2}
             END {for (c in rss) printf " rss_%s=%dM", (c ~ /^airthings/ ? "bridge" : c),
                                        rss[c] / 1024}')
echo "$line"
