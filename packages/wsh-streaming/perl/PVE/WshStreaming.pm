package PVE::WshStreaming;

# What the API module PVE::API2::WshStreaming (the node's "Streaming" panel) knows about streaming
# VMs to Moonlight with Wolf in a container: the streaming containers of this node, the uid their
# root has on the node, what the node needs, and the state of each VM's D-Bus display.
#
# All of it is read only and comes from the node itself: the guests' configurations, the buses'
# sockets and policies qemu-server made, /etc/subuid, /etc/subgid and the rules in
# /etc/udev/rules.d. No command is run, and nothing in a container is read or talked to: its root
# may put anything there (a symbolic link that resolves on the node, for one).

use strict;
use warnings;

use PVE::LXC;
use PVE::LXC::Config;
use PVE::QemuConfig;
use PVE::QemuServer;
use PVE::QemuServer::Helpers;

# Raised when a method's result changes in a way the panel (pve-manager) has to know about
use constant API_VERSION => 1;

# The host uid of root in an unprivileged container without lxc.idmap lines (PVE's default mapping)
use constant DEFAULT_ROOT_UID => 100000;

use constant MAX_ID => 4294967294;

# Only a qemu-server with the wsh-pve patches has it. The package depends on one, but a stock one
# with a higher version can replace it: then 'supported' is false instead of the module not loading.
my $have_dbus_display = eval { require PVE::QemuServer::DBusDisplay; 1 };

# Subs, so the tests can point them elsewhere
sub have_dbus_display {
    my $ok =
        $have_dbus_display
        && PVE::QemuServer::DBusDisplay->can('config_uids')
        && PVE::QemuServer::option_exists('dbus-display-uids');
    return $ok ? 1 : 0;
}

sub bus_dir {
    return '/run/wsh-dbus-display';
}

sub uinput_path {
    return '/dev/uinput';
}

sub subid_path {
    my ($type) = @_;
    return $type eq 'u' ? '/etc/subuid' : '/etc/subgid';
}

sub udev_rules_dir {
    return '/etc/udev/rules.d';
}

sub ct_list {
    return PVE::LXC::config_list();
}

sub ct_config {
    my ($ctid) = @_;
    return PVE::LXC::Config->load_config($ctid);
}

sub ct_running {
    my ($ctid) = @_;
    return PVE::LXC::check_running($ctid) ? 1 : 0;
}

sub vm_list {
    return PVE::QemuServer::config_list();
}

sub vm_config {
    my ($vmid) = @_;
    return PVE::QemuConfig->load_config($vmid);
}

sub vm_running {
    my ($vmid) = @_;
    return PVE::QemuServer::Helpers::vm_running_locally($vmid) ? 1 : 0;
}

my sub issue {
    my ($level, $text) = @_;
    chomp $text;
    return { level => $level, text => $text };
}

my sub read_lines {
    my ($path) = @_;
    open(my $fh, '<', $path) or return undef;
    my @lines = <$fh>;
    close($fh);
    chomp @lines;
    return \@lines;
}

# Whether a mount's source is the directory with the VMs' buses. Compared as text, without looking
# at the file system: '/var/run' is '/run', and a path with '..' is never taken for it.
sub is_bus_dir {
    my ($path) = @_;
    return 0 if !defined($path) || $path !~ m!^/!;
    my @parts = grep { $_ ne '' && $_ ne '.' } split(m!/!, $path);
    return 0 if grep { $_ eq '..' } @parts;
    shift @parts if @parts > 1 && $parts[0] eq 'var' && $parts[1] eq 'run';
    return '/' . join('/', @parts) eq bus_dir() ? 1 : 0;
}

# The option (lxc.mount.entry, mp0, ...) that gives a container the buses' directory, which makes
# it a streaming container, or undef. Snapshots and pending changes don't count.
sub bus_mount_key {
    my ($conf) = @_;

    for my $entry (($conf->{lxc} // [])->@*) {
        my ($key, $value) = @$entry;
        next if $key ne 'lxc.mount.entry';
        my ($source, $target, undef, $options) = split(' ', $value);
        next if !defined($options) || !is_bus_dir($source);
        return $key if grep { $_ eq 'bind' || $_ eq 'rbind' } split(/,/, $options);
    }

    for my $key (sort grep { m/^mp\d+$/ } keys %$conf) {
        my $mp = eval { PVE::LXC::Config->parse_volume($key, $conf->{$key}, 1) };
        return $key if $mp && is_bus_dir($mp->{volume});
    }

    return undef;
}

# The container's lxc.idmap lines as [type, container id, host id, count]. Dies on a line it can't
# read.
sub parse_idmap {
    my ($conf) = @_;

    my @idmap;
    for my $entry (($conf->{lxc} // [])->@*) {
        my ($key, $value) = @$entry;
        next if $key ne 'lxc.idmap';
        die "can't read 'lxc.idmap: $value'\n"
            if $value !~ m/^\s*([ug])\s+(\d{1,10})\s+(\d{1,10})\s+(\d{1,10})\s*$/a;
        my ($type, $ct, $host, $count) = ($1, $2 + 0, $3 + 0, $4 + 0);
        die "'lxc.idmap: $value' is out of range\n"
            if $count < 1 || $ct + $count - 1 > MAX_ID || $host + $count - 1 > MAX_ID;
        push @idmap, [$type, $ct, $host, $count];
    }
    return \@idmap;
}

# The node's uid of the container's root: what its lxc.idmap maps 0 to, else 100000 (unprivileged)
# or 0 (privileged). Any lxc.idmap line turns PVE's default mapping off, so lines that don't map
# uid 0 leave it unknown, never 0 (PVE::LXC::parse_id_maps() would say 0). Dies when it's unknown.
sub ct_root_uid {
    my ($conf) = @_;

    my $idmap = parse_idmap($conf);
    return $conf->{unprivileged} ? DEFAULT_ROOT_UID : 0 if !@$idmap;

    my %uids = map { $_->[2] => 1 } grep { $_->[0] eq 'u' && $_->[1] == 0 } @$idmap;
    my @uids = keys %uids;
    die "no lxc.idmap line maps the container's uid 0\n" if !@uids;
    die "several lxc.idmap lines map the container's uid 0\n" if @uids > 1;
    return $uids[0] + 0;
}

# root's ranges in /etc/subuid ('u') or /etc/subgid ('g'), as [first id, count]
sub root_subids {
    my ($type) = @_;
    my @ranges;
    for my $line ((read_lines(subid_path($type)) // [])->@*) {
        push @ranges, [$1 + 0, $2 + 0] if $line =~ m/^(?:root|0):(\d{1,10}):(\d{1,10})\s*$/a;
    }
    return \@ranges;
}

# Whether the ranges cover $count ids from $first on (adjacent ranges may share them)
sub ranges_cover {
    my ($ranges, $first, $count) = @_;
    my $next = $first;
    for my $range (sort { $a->[0] <=> $b->[0] } @$ranges) {
        my ($start, $len) = @$range;
        last if $start > $next;
        $next = $start + $len if $start + $len > $next;
    }
    return $next >= $first + $count ? 1 : 0;
}

# Whether a udev rule on the node gives Wolf's input devices to the uid (the display reference,
# "On a node"). Comments don't count; a rule may go over several lines.
sub have_udev_rule {
    my ($uid) = @_;
    for my $path (sort glob(udev_rules_dir() . '/*.rules')) {
        my $lines = read_lines($path) // next;
        my $text = join("\n", grep { !m/^\s*#/ } @$lines);
        $text =~ s/\\\n//g;
        for my $rule (split(/\n/, $text)) {
            return 1 if $rule =~ m/ATTRS?\{name\}=="Wolf/ && $rule =~ m/\bOWNER:?="\Q$uid\E"/;
        }
    }
    return 0;
}

# What every streaming container on this node needs
sub node_checks {
    my $dir = bus_dir();
    my $uinput = uinput_path();
    return [
        {
            id => 'qemu-server',
            text => "qemu-server has the D-Bus display and dbus-display-uids",
            ok => have_dbus_display(),
            fix => "Install the wsh-pve qemu-server and prefer it over Proxmox's (the setup"
                . " guide, 'Keeping the patched packages').",
        },
        {
            id => 'bus-dir',
            text => "$dir exists",
            ok => -d $dir ? 1 : 0,
            fix => "It appears when the first VM with the D-Bus display starts after the node"
                . " booted, and a streaming container needs it at its own start: start such a VM,"
                . " then restart the container.",
        },
        {
            id => 'uinput',
            text => "$uinput exists (for Wolf's keyboard and mouse)",
            ok => -c $uinput ? 1 : 0,
            fix => "Load the kernel module on the node, as root: modprobe uinput",
        },
    ];
}

# What one streaming container, whose root is $uid on the node, needs there
my sub ct_checks {
    my ($conf, $uid) = @_;

    return [] if $uid == 0;

    my @checks;
    my $idmap = parse_idmap($conf);
    for my $type ('u', 'g') {
        my @maps = grep { $_->[0] eq $type } @$idmap;
        next if !@maps;
        my $path = subid_path($type);
        my $ranges = root_subids($type);
        my @missing = grep { !ranges_cover($ranges, $_->[2], $_->[3]) } @maps;
        my $lines = join(' and ', map { "root:$_->[2]:$_->[3]" } @missing);
        push @checks, {
            id => $type eq 'u' ? 'subuid' : 'subgid',
            text => "$path lets root map the container's ids",
            ok => @missing ? 0 : 1,
            fix => @missing ? "Add to $path on the node, as root: $lines" : '',
        };
    }

    push @checks, {
        id => 'udev-rule',
        text => "A udev rule gives Wolf's input devices to uid $uid",
        ok => have_udev_rule($uid),
        fix => "Without it the client's keyboard and mouse don't reach the VM. Put the rule from"
            . " the display reference ('On a node') in "
            . udev_rules_dir()
            . " with OWNER=\"$uid\", then run: udevadm control --reload",
    };

    return \@checks;
}

# The streaming containers of this node, by ID; 'uid' is missing when it can't be told
sub containers {
    my @res;
    for my $ctid (sort { $a <=> $b } keys ct_list()->%*) {
        my $conf = eval { ct_config($ctid) };
        if (my $err = $@) {
            # destroyed or migrated away since the list was made, or not readable
            warn "wsh-streaming: CT $ctid: $err";
            next;
        }
        my $mount = bus_mount_key($conf) // next;

        my $ct = {
            ctid => $ctid + 0,
            hostname => $conf->{hostname} // "CT$ctid",
            running => ct_running($ctid),
            unprivileged => $conf->{unprivileged} ? 1 : 0,
            mount => $mount,
            checks => [],
            issues => [],
        };
        push @res, $ct;

        my $uid = eval { ct_root_uid($conf) };
        if (my $err = $@) {
            push $ct->{issues}->@*,
                issue('error', "The uid its root has on the node is unknown: $err");
            next;
        }
        $ct->{uid} = $uid;
        $ct->{checks} = ct_checks($conf, $uid);
        if ($uid == 0) {
            push $ct->{issues}->@*, issue(
                'warning',
                "Its root is root on the node, which every VM's bus lets in, whatever the VM's"
                    . " dbus-display-uids.",
            );
        } elsif ($uid == DEFAULT_ROOT_UID) {
            push $ct->{issues}->@*, issue(
                'warning',
                "Its root is uid $uid on the node, as in every unprivileged container with PVE's"
                    . " default mapping. Any of them that has the buses' directory may use the"
                    . " same VMs' buses; a uid range of its own (lxc.idmap) avoids that.",
            );
        }
    }
    return \@res;
}

# The options the D-Bus display depends on
my @display_options = qw(vga audio0 dbus-display-uids);

# The display options with the pending changes applied: what the VM's next start uses
sub next_config {
    my ($conf) = @_;

    my $pending = $conf->{pending} // {};
    my $delete = PVE::QemuConfig->parse_pending_delete($pending->{delete});
    my $res = {};
    for my $opt (@display_options) {
        my $value = $delete->{$opt} ? undef : $conf->{$opt};
        $value = $pending->{$opt} if defined($pending->{$opt});
        $res->{$opt} = $value if defined($value);
    }
    return $res;
}

# A configuration's display settings. What can't be read is left out and named in 'errors'.
sub display_settings {
    my ($conf) = @_;

    my $res = { display => 'vnc', gl => 0, uids => [], errors => [] };
    if (defined($conf->{vga})) {
        # parse_vga() only warns
        my $err = '';
        local $SIG{__WARN__} = sub { $err .= $_[0] };
        if (my $vga = PVE::QemuServer::parse_vga($conf->{vga})) {
            $res->{vga} = $vga;
            $res->{display} = PVE::QemuServer::DBusDisplay::vga_display($vga);
            $res->{gl} = PVE::QemuServer::DBusDisplay::vga_display_gl($vga) ? 1 : 0;
        } else {
            push $res->{errors}->@*, "Can't read 'vga': $err";
        }
    }
    $res->{audio} = eval { PVE::QemuServer::conf_has_audio($conf) };
    push $res->{errors}->@*, "Can't read 'audio0': $@" if $@;
    my $uids = eval { PVE::QemuServer::DBusDisplay::parse_uids($conf->{'dbus-display-uids'}) };
    push $res->{errors}->@*, "Can't read 'dbus-display-uids': $@" if $@;
    $res->{uids} = $uids if $uids;
    return $res;
}

my sub uses_dbus {
    my ($settings) = @_;
    return 1 if $settings->{display} eq 'dbus' || $settings->{uids}->@*;
    return 1 if $settings->{audio} && $settings->{audio}->{backend} eq 'dbus';
    return $settings->{errors}->@* ? 1 : 0;
}

# The issue of a VM whose bus refuses a container. The container's ID and uid are only named when
# the user may see it.
my sub refused_issue {
    my ($level, $vmid, $ct, $next_uids) = @_;

    my $who =
        $ct->{visible}
        ? "container $ct->{ctid} (its root is uid $ct->{uid} on the node)"
        : "a streaming container you may not see";

    return issue(
        $level,
        "The VM's bus refuses $who: it was started before dbus-display-uids had the uid."
            . " Stop and start the VM.",
    ) if grep { $_ == $ct->{uid} } @$next_uids;

    my $fix = "Someone who may see the container can tell its uid.";
    if ($ct->{visible}) {
        my $value = join(';', sort { $a <=> $b } @$next_uids, $ct->{uid});
        $fix = "On the node, as root: qm set $vmid --dbus-display-uids '$value',"
            . " then stop and start the VM if it runs.";
    }
    return issue(
        $level,
        "The VM's bus refuses $who: dbus-display-uids doesn't have the uid. $fix",
    );
}

# One VM's row, or undef for a VM that has nothing to do with the D-Bus display (unless $all).
# $cts: containers(), with 'visible' set on those whose ID and uid may be named.
sub vm_row {
    my ($vmid, $conf, $running, $cts, $all) = @_;

    my $next_conf = next_config($conf);
    my $next = display_settings($next_conf);
    # a running VM has what it was started with; a stopped one gets its pending changes at its start
    my $now = $running ? display_settings($conf) : $next;
    return undef if !$all && !uses_dbus($now) && !uses_dbus($next);

    my $socket = $running && -S PVE::QemuServer::DBusDisplay::socket_path($vmid) ? 1 : 0;
    my $row = {
        vmid => $vmid + 0,
        name => $conf->{name} // "VM $vmid",
        running => $running ? 1 : 0,
        display => $now->{display},
        gl => $now->{gl},
        uids => [map { $_ + 0 } $now->{uids}->@*], # parse_uids() gives strings
        socket => $socket,
        issues => [],
    };
    $row->{audio} = $now->{audio}->{backend} if $now->{audio};
    my $issues = $row->{issues};

    my @errors = $next->{errors}->@*;
    @errors = $now->{errors}->@* if !@errors;
    if (@errors) {
        push @$issues, map { issue('error', $_) } @errors;
        return $row;
    }

    my @changed = grep { ($conf->{$_} // '') ne ($next_conf->{$_} // '') } @display_options;
    push @$issues, issue(
        'warning',
        'Pending changes (' . join(', ', @changed) . '): stop and start the VM.',
    ) if $running && @changed;

    eval {
        my $uids = join(';', $next->{uids}->@*);
        PVE::QemuServer::DBusDisplay::assert_config($next->{vga}, $next->{audio}, $uids);
    };
    push @$issues, issue('error', "The VM can't start like this: $@") if $@;

    return $row if $now->{display} ne 'dbus';

    push @$issues, issue(
        'error',
        "The VM runs, but its bus isn't there: stop and start the VM.",
    ) if $running && !$socket;

    # a running bus has the uids from the VM's start
    my $bus_uids = $now->{uids};
    if ($socket) {
        my $path = PVE::QemuServer::DBusDisplay::config_path($vmid);
        $bus_uids = PVE::QemuServer::DBusDisplay::config_uids($path);
    }
    my %lets_in = map { $_ => 1 } 0, @$bus_uids;

    my @known = grep { defined($_->{uid}) } @$cts;
    my @refused = grep { !$lets_in{ $_->{uid} } } @known;
    if (@known) {
        my $ok = @refused < @known;
        $row->{'uid-ok'} = $ok ? 1 : 0;
        # with several containers the VM may be meant for one of them only
        my $level = $ok ? 'info' : 'error';
        push @$issues, map { refused_issue($level, $vmid, $_, $next->{uids}) } @refused;
    }

    my $audio = $row->{audio};
    if (!defined($audio)) {
        push @$issues, issue('info', "No audio device: the stream has no sound.");
    } elsif ($audio ne 'dbus') {
        push @$issues,
            issue('info', "The audio driver is '$audio', not 'dbus': the stream has no sound.");
    }

    return $row;
}

# The rows of this node's VMs for which $may_see->($vmid) is true, without the templates
sub vm_rows {
    my ($cts, $may_see, $all) = @_;

    return [] if !have_dbus_display();

    my @rows;
    for my $vmid (sort { $a <=> $b } keys vm_list()->%*) {
        next if !$may_see->($vmid);
        my $row = eval {
            my $conf = vm_config($vmid);
            return undef if PVE::QemuConfig->is_template($conf);
            return vm_row($vmid, $conf, vm_running($vmid), $cts, $all);
        };
        # destroyed or migrated away since the list was made, or not readable
        warn "wsh-streaming: VM $vmid: $@" if $@;
        push @rows, $row if $row;
    }
    return \@rows;
}

1;
