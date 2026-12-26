#!/bin/sh
# The dial-in ISP of the retro net's stage 5 on FreeBSD 4.11 (RETRONET.md, "Stage 5: the FreeBSD ISP"):
# run as root in the guest by freebsd4-firstboot.py, kept there as /usr/local/sbin/isp-setup.
#
#   isp-setup packages DIR   install the ISP's packages from DIR (packages/All of the packages disc)
#   isp-setup config         write every configuration file from /etc/isp.conf; again after changing it
#   isp-setup console vga|serial
#                            vga: the console on the screen and mgetty on both serial ports, the ISP's
#                            normal state; serial: the console on COM1 and no dial-in lines
#   isp-setup check          one line per service: "ok ..." or "FAIL ..."; exit 1 when any failed
#
# The addresses, names, lines and accounts are /etc/isp.conf's. The accounts' passwords are public lab
# defaults: the machine belongs on an isolated retro network only.
PATH=/sbin:/bin:/usr/sbin:/usr/bin:/usr/local/sbin:/usr/local/bin; export PATH
umask 022
CONF=/etc/isp.conf
# gettext: ircd needs its libintl.so.6, which the package does not say
PACKAGES="gettext-0.14.1 mgetty-1.1.31 qpopper-4.0.5_2 apache-1.3.33_1 inn-2.4.1_1 squid-2.5.7_5 ircd-hybrid-7.0.2 lynx-2.8.5"
MGETTY=/usr/local/etc/mgetty+sendfax

die() { echo "isp-setup: $*" >&2; exit 1; }

# keep FILE: a copy of the file as installed, once
keep() { [ -f "$1.dist" ] || [ ! -f "$1" ] || cp -p "$1" "$1.dist"; }

# block FILE: stdin as this script's part of FILE, in place of the one it wrote before
block() {
	touch "$1"
	sed '/^# isp-setup begin/,/^# isp-setup end/d' "$1" > "$1.new"
	{ echo "# isp-setup begin"; cat; echo "# isp-setup end"; } >> "$1.new"
	cat "$1.new" > "$1"
	rm -f "$1.new"
}

load() {
	[ -f $CONF ] || die "no $CONF"
	# shellcheck source=/dev/null
	. $CONF
	ISP_FQDN=$ISP_HOST.$ISP_DOMAIN
	# the callers' name server: this machine's BIND, unless isp.conf names another
	ISP_CALLER_DNS=${ISP_CALLER_DNS:-$ISP_ADDR}
	ISP_NETWORK=`echo $ISP_ADDR | sed 's/\.[0-9]*$//'`
}

packages() {
	[ -d "$1" ] || die "no directory $1"
	cd "$1" || exit 1
	for p in $PACKAGES; do
		if pkg_info -e $p; then
			echo "$p: installed already"
		else
			# no questions: the packages' install scripts would ask at the terminal
			BATCH=yes PACKAGE_BUILDING=yes pkg_add $p.tgz < /dev/null || die "pkg_add $p failed"
			echo "$p: installed"
		fi
	done
}

network() {
	block /etc/rc.conf <<EOF
hostname="$ISP_FQDN"
ifconfig_$ISP_NIC="inet $ISP_ADDR netmask $ISP_NETMASK"
defaultrouter="$ISP_GATEWAY"
gateway_enable="YES"
named_enable="YES"
sendmail_enable="YES"
inetd_enable="YES"
syslogd_flags="-ss"
EOF
	block /etc/hosts <<EOF
$ISP_ADDR	$ISP_FQDN $ISP_HOST
EOF
	cat > /etc/resolv.conf <<EOF
domain $ISP_DOMAIN
nameserver 127.0.0.1
EOF
}

accounts() {
	for u in $ISP_USERS; do
		user=${u%%:*} pass=${u#*:}
		if ! id $user > /dev/null 2>&1; then
			pw useradd $user -m -s /bin/sh -c "$user" || die "pw useradd $user"
		fi
		echo "$pass" | pw usermod $user -h 0
		h=/home/$user
		[ -f $h/.plan ] || echo "Welcome to your shell account at $ISP_NAME." > $h/.plan
		mkdir -p $h/public_html
		[ -f $h/public_html/index.html ] || cat > $h/public_html/index.html <<EOF
<html><head><title>$user's home page</title></head>
<body><h1>$user's home page</h1>Under construction!</body></html>
EOF
		chown -R $user:$user $h
		chmod 755 $h
	done
}

# --- the dial-in lines: mgetty answers, login: or PPP -------------------------------------------------

lines() {
	block $MGETTY/mgetty.config <<EOF
speed 115200
data-only yes
modem-type data
init-chat "" ATZ OK ATE0 OK
rings 1
answer-chat "" ATA CONNECT \\c \\r
issue-file /etc/issue.isp
login-prompt @ login: 
EOF
	printf '\r\n%s dial-in (%s)\r\n\r\n' "$ISP_NAME" "$ISP_NUMBER" > /etc/issue.isp
	# a caller that speaks PPP at the login prompt gets ppp(8); everybody else login(1)
	cat > $MGETTY/login.config <<EOF
/AutoPPP/	-	a_ppp	/usr/local/sbin/isp-ppp
*	-	-	/usr/bin/login @
EOF
	chmod 600 $MGETTY/login.config
	cat > /usr/local/sbin/isp-ppp <<'EOF'
#!/bin/sh
# mgetty's AutoPPP program: ppp(8) on the caller's line, with the line's own address (ppp.conf)
exec /usr/sbin/ppp -quiet -direct dialin `basename \`tty\``
EOF
	chmod 755 /usr/local/sbin/isp-ppp
	keep /etc/ppp/ppp.conf
	{
		cat <<EOF
# The ISP's dial-in PPP (isp-setup): PAP against the system's accounts (passwdauth), one address of
# the pool per line, published on the LAN by proxy ARP
default:
 set log Phase Chat LCP IPCP CCP tun command

dialin:
 set timeout 0
 enable pap
 enable passwdauth
 disable chap MSChap MSChapV2
 enable proxy
 enable lqr
 set lqrperiod 30
# No compression: a Linux caller's pppd takes Deflate, and then none of 4.11's packets decompress there
 disable deflate deflate24 pred1
 deny deflate deflate24 pred1
# twice: with one address the second is 255.255.255.255
 set dns $ISP_CALLER_DNS $ISP_CALLER_DNS
 accept dns

EOF
		set -- $ISP_POOL
		for l in $ISP_LINES; do
			[ -n "$1" ] || die "ISP_POOL has fewer addresses than ISP_LINES lines"
			printf '%s:\n set ifaddr %s %s 255.255.255.255\n\n' $l $ISP_ADDR $1
			shift
		done
	} > /etc/ppp/ppp.conf
	chmod 600 /etc/ppp/ppp.conf
}

# isp.conf's lines on (mgetty in /etc/ttys) or off
ttys() {
	keep /etc/ttys
	sed '/# isp-setup$/d' /etc/ttys > /etc/ttys.new
	for l in $ISP_LINES; do
		[ "$1" = off ] || printf '%s\t"/usr/local/sbin/mgetty"\tdialup\ton insecure # isp-setup\n' $l
	done >> /etc/ttys.new
	cat /etc/ttys.new > /etc/ttys
	rm -f /etc/ttys.new
}

console() {
	case $1 in
	vga)	con=vidconsole getty=off; ttys on ;;
	serial)	con=comconsole getty=on; ttys off ;;
	*)	die "console vga|serial" ;;
	esac
	sed '/^console=/d' /boot/loader.conf > /boot/loader.conf.new
	echo "console=\"$con\"" >> /boot/loader.conf.new
	cat /boot/loader.conf.new > /boot/loader.conf
	rm -f /boot/loader.conf.new
	perl -pi -e "s/^(ttyd0\\s+\"[^\"]+\"\\s+\\S+\\s+)(on|off)/\${1}$getty/" /etc/ttys
	echo "console on ${1}, from the next boot"
}

# --- the ISP's services -------------------------------------------------------------------------------

dns() { # BIND 8: the ISP's own zone, everything else from the gateway
	keep /etc/namedb/named.conf
	cat > /etc/namedb/localhost.rev <<EOF
\$TTL 3600
@	IN SOA	$ISP_FQDN. root.$ISP_FQDN. ( 1 10800 3600 604800 3600 )
	IN NS	$ISP_FQDN.
1	IN PTR	localhost.
EOF
	cat > /etc/namedb/localhost.zone <<EOF
\$TTL 3600
@	IN SOA	$ISP_FQDN. root.$ISP_FQDN. ( 1 10800 3600 604800 3600 )
	IN NS	$ISP_FQDN.
	IN A	127.0.0.1
EOF
	cat > /etc/namedb/named.conf <<EOF
options {
	directory "/etc/namedb";
	forward only;
	forwarders { $ISP_GATEWAY; };
};
// forward only never asks the roots, but without them BIND 8 answers SERVFAIL and forwards nothing
zone "." { type hint; file "named.root"; };
zone "localhost" { type master; file "localhost.zone"; };
zone "0.0.127.in-addr.arpa" { type master; file "localhost.rev"; };
zone "$ISP_DOMAIN" { type master; file "isp.zone"; };
EOF
	cat > /etc/namedb/isp.zone <<EOF
\$TTL 3600
@	IN SOA	$ISP_FQDN. root.$ISP_FQDN. ( 1 10800 3600 604800 3600 )
	IN NS	$ISP_FQDN.
	IN MX	10 $ISP_FQDN.
	IN A	$ISP_ADDR
$ISP_HOST	IN A	$ISP_ADDR
EOF
	for n in www mail pop smtp news ftp irc proxy; do
		[ $n = $ISP_HOST ] || printf '%s\tIN CNAME\t%s.\n' $n $ISP_FQDN
	done >> /etc/namedb/isp.zone
	reverse $ISP_ADDR $ISP_FQDN
	i=1
	for a in $ISP_POOL; do
		printf 'dialup%s\tIN A\t%s\n' $i $a >> /etc/namedb/isp.zone
		reverse $a dialup$i.$ISP_DOMAIN
		i=$(($i + 1))
	done
}

# reverse ADDRESS NAME: a zone of its own for one address, the rest of the subnet is the gateway's.
# Without it ircd and sendmail wait for the gateway to name the ISP's own hosts.
reverse() {
	z=`echo $1 | awk -F. '{ print $4 "." $3 "." $2 "." $1 ".in-addr.arpa" }'`
	echo "zone \"$z\" { type master; file \"$1.rev\"; };" >> /etc/namedb/named.conf
	cat > /etc/namedb/$1.rev <<EOF
\$TTL 3600
@	IN SOA	$ISP_FQDN. root.$ISP_FQDN. ( 1 10800 3600 604800 3600 )
	IN NS	$ISP_FQDN.
	IN PTR	$2.
EOF
}

mail() { # sendmail takes the domain's mail and relays the callers'; qpopper from inetd
	printf '%s\n' $ISP_DOMAIN $ISP_FQDN mail.$ISP_DOMAIN > /etc/mail/local-host-names
	{
		printf '%s\tRELAY\n' 127.0.0.1
		for a in $ISP_POOL; do printf '%s\tRELAY\n' $a; done
	} > /etc/mail/access
	(cd /etc/mail && makemap hash access < access) || die "makemap access"
	block /etc/inetd.conf <<EOF
ftp	stream	tcp	nowait	root	/usr/libexec/ftpd	ftpd -l
telnet	stream	tcp	nowait	root	/usr/libexec/telnetd	telnetd
pop3	stream	tcp	nowait	root	/usr/local/libexec/qpopper	qpopper -s
EOF
}

ftp() { # anonymous FTP beside the users' own
	id ftp > /dev/null 2>&1 || pw useradd ftp -d /var/ftp -s /nonexistent -c "Anonymous FTP" || die "pw useradd ftp"
	mkdir -p /var/ftp/pub
	[ -f /var/ftp/pub/README ] || echo "Files of $ISP_NAME." > /var/ftp/pub/README
}

web() { # Apache 1.3: the ISP's home page and the users' ~user pages
	C=/usr/local/etc/apache/httpd.conf
	block /etc/rc.conf.local <<EOF
apache_enable="YES"
squid_enable="YES"
EOF
	[ -f $C ] || die "no $C"
	sed -e "s/^#*ServerName .*/ServerName www.$ISP_DOMAIN/" -e "s/^ServerAdmin .*/ServerAdmin webmaster@$ISP_DOMAIN/" \
		$C-dist > $C
	D=/usr/local/www/data
	# the package's data directory may be a link to its sample pages
	[ ! -h $D ] || rm -f $D
	mkdir -p $D
	{
		echo "<html><head><title>$ISP_NAME</title></head>"
		echo "<body><h1>$ISP_HOMEPAGE</h1>Welcome to $ISP_NAME."
		echo "<h2>Our users</h2><ul>"
		for u in $ISP_USERS; do echo "<li><a href=\"/~${u%%:*}/\">${u%%:*}</a>"; done
		echo "</ul></body></html>"
	} > $D/index.html
}

proxy() { # Squid 2.5 for the callers and the LAN; it fetches through the gateway like any guest
	cat > /usr/local/etc/squid/squid.conf <<EOF
http_port 3128
visible_hostname proxy.$ISP_DOMAIN
cache_effective_user squid
cache_effective_group squid
cache_mem 8 MB
cache_dir ufs /usr/local/squid/cache 100 16 256
coredump_dir /usr/local/squid/cache
dns_nameservers 127.0.0.1
refresh_pattern . 0 20% 4320
acl all src 0.0.0.0/0.0.0.0
acl us src 127.0.0.1/255.255.255.255 $ISP_NETWORK.0/255.255.255.0
acl CONNECT method CONNECT
acl SSL_ports port 443 563
http_access deny CONNECT !SSL_ports
http_access allow us
http_access deny all
EOF
	chown root:squid /usr/local/etc/squid/squid.conf
	chown -R squid:squid /usr/local/squid
	[ -d /usr/local/squid/cache/00 ] || /usr/local/sbin/squid -z || die "squid -z"
}

news() { # INN 2.4: a local news server with the ISP's own groups, read and posted to by the callers
	N=/usr/local/news
	sed -e "s/^pathhost:.*/pathhost: news.$ISP_DOMAIN/" -e "s/^organization:.*/organization: \"$ISP_NAME\"/" \
		-e '/^domain:/d' $N/etc/inn.conf.dist > $N/etc/inn.conf
	echo "domain: $ISP_DOMAIN" >> $N/etc/inn.conf
	cat > $N/etc/storage.conf <<EOF
method tradspool {
	newsgroups: *
	class: 0
}
EOF
	cat > $N/etc/readers.conf <<EOF
auth "us" {
	hosts: "localhost, 127.0.0.1, stdin, $ISP_NETWORK.*"
	default: "<us>"
}
access "us" {
	users: "<us>"
	newsgroups: "*"
	access: RPA
}
EOF
	for g in $ISP_NEWSGROUPS; do
		grep "^$g " $N/db/active > /dev/null || echo "$g 0000000000 0000000001 y" >> $N/db/active
		grep "^$g	" $N/db/newsgroups > /dev/null || printf '%s\t%s\n' $g "$ISP_NAME's $g" >> $N/db/newsgroups
	done
	mkdir -p /var/log/news/OLD
	chown news:news $N/etc/inn.conf $N/etc/storage.conf $N/etc/readers.conf
	chown -R news:news $N/db $N/run $N/spool /var/log/news
}

chat() { # ircd-hybrid 7: one server for the callers (stage 7's IRC network starts here)
	I=/usr/local/etc/ircd-hybrid
	M=/usr/local/share/ircd-hybrid-7.0.2/modules
	mkdir -p $I /usr/local/logs
	cat > $I/ircd.conf <<EOF
serverinfo {
	name = "irc.$ISP_DOMAIN";
	description = "$ISP_NAME";
	network_name = "RetroNet";
	network_desc = "$ISP_NAME";
	hub = no;
	max_clients = 64;
};
administrator {
	name = "$ISP_NAME";
	description = "Operator";
	email = "root@$ISP_DOMAIN";
};
class {
	name = "users";
	ping_time = 90 seconds;
	number_per_ip = 10;
	max_number = 60;
	sendq = 100 kbytes;
};
auth {
	user = "*@*";
	class = "users";
};
listen {
	port = 6667;
};
modules {
	path = "$M";
	path = "$M/autoload";
};
EOF
	for f in kline dline xline cresv nresv; do [ -f $I/$f.conf ] || : > $I/$f.conf; done
	echo "Welcome to the IRC server of $ISP_NAME." > $I/ircd.motd
	chown -R ircd:ircd $I /usr/local/logs
}

config() {
	load
	[ -e /home ] || { mkdir -p /usr/home && ln -s usr/home /home; }
	network
	accounts
	lines
	dns
	mail
	ftp
	web
	proxy
	news
	chat
	echo "configured from $CONF"
}

# --- the checks -----------------------------------------------------------------------------------------

# talk PORT REGEX [LINE]...: connect to this machine, send the lines, print what comes back until
# REGEX or 20 s
talk() {
	perl -e '
		use Socket;
		my ($addr, $port, $rx, @send) = @ARGV;
		$SIG{ALRM} = sub { print $got; exit 1 };
		alarm 20;
		socket(S, PF_INET, SOCK_STREAM, getprotobyname("tcp")) && connect(S, sockaddr_in($port, inet_aton($addr)))
			or do { print "port $port: $!"; exit 1 };
		select((select(S), $| = 1)[0]);
		print S map { "$_\r\n" } @send;
		while (sysread(S, $b, 4096)) { $got .= $b; last if $got =~ /$rx/ }
		print $got;
		exit($got =~ /$rx/ ? 0 : 1);
	' $ISP_ADDR "$@"
}

result() { # NAME OUTPUT-OK(0|1) OUTPUT
	if [ $2 -eq 0 ]; then
		echo "ok $1"
	else
		echo "FAIL $1: `echo "$3" | tail -3 | tr '\r\n' '  ' | cut -c1-150`"
		failed=1
	fi
}

try() { # NAME COMMAND...
	name=$1; shift
	out=`"$@" 2>&1`
	result "$name" $? "$out"
}

check() {
	load
	failed=0
	set -- $ISP_USERS
	user=${1%%:*} pass=${1#*:}
	for l in $ISP_LINES; do
		try "mgetty on $l" sh -c "ps -axww | grep '[m]getty.*$l'"
	done
	try "home page" talk 80 "$ISP_HOMEPAGE" "GET / HTTP/1.0" ""
	try "~$user page" talk 80 "$user's home page" "GET /~$user/ HTTP/1.0" ""
	try "dns: www.$ISP_DOMAIN" sh -c "dig @127.0.0.1 www.$ISP_DOMAIN a +short 2>&1 | grep '$ISP_ADDR'"
	stamp=isp-check-$$
	try "smtp" talk 25 "250 2.0.0 .*accepted" "HELO check" "MAIL FROM:<$user@$ISP_DOMAIN>" "RCPT TO:<$user@$ISP_DOMAIN>" DATA \
		"Subject: $stamp" "" "$stamp" .
	sleep 3
	try "pop3: the mail is there" talk 110 "$stamp" "USER $user" "PASS $pass" "RETR 1" "DELE 1" QUIT
	try "ftp: $user" talk 21 "\n230 " "USER $user" "PASS $pass"
	try "ftp: anonymous" talk 21 "\n230 " "USER anonymous" "PASS check@"
	set -- $ISP_NEWSGROUPS
	try "nntp: $1" talk 119 "\n211 .*$1" "MODE READER" "GROUP $1"
	try "proxy" talk 3128 "$ISP_HOMEPAGE" "GET http://www.$ISP_DOMAIN/ HTTP/1.0" ""
	try "irc" talk 6667 " 001 " "NICK check$$" "USER check 0 * :check"
	return $failed
}

case $1 in
packages)	packages "$2" ;;
config)		config ;;
console)	load; console "$2" ;;
check)		check ;;
*)		die "packages DIR | config | console vga|serial | check" ;;
esac
