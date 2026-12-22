package PVE::WshStreaming;

# What the API module PVE::API2::WshStreaming (the node's "Streaming" panel) knows about streaming
# VMs to Moonlight with Wolf in a container: the streaming containers of this node, the uid their
# root has on the node, what the node needs, and the state of each VM's D-Bus display.
#
# What it reads comes from the node itself: the guests' configurations, the buses' sockets and
# policies qemu-server made, /etc/subuid, /etc/subgid and the rules in /etc/udev/rules.d. Nothing in
# a container is read from the node: its root may put anything there (a symbolic link that resolves
# on the node, for one). Only the calls that manage Wolf (root@pam only) run a command, the
# container's wsh-wolf through pct exec, inside the container.

use strict;
use warnings;

use PVE::LXC;
use PVE::LXC::Config;
use PVE::QemuConfig;
use PVE::QemuServer;
use PVE::QemuServer::Helpers;
use PVE::Tools;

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

# A check's result: what is there when it passed, else what is missing, and the fix
my sub check {
    my ($id, $ok, $good, $bad, $fix) = @_;
    return { id => $id, ok => $ok ? 1 : 0, text => $ok ? $good : $bad, fix => $fix };
}

# What every streaming container on this node needs
sub node_checks {
    my $dir = bus_dir();
    my $uinput = uinput_path();
    return [
        check(
            'qemu-server',
            have_dbus_display(),
            "qemu-server has the D-Bus display and dbus-display-uids",
            "qemu-server lacks the D-Bus display or dbus-display-uids",
            "Install the wsh-pve qemu-server and prefer it over Proxmox's (the setup"
                . " guide, 'Keeping the patched packages').",
        ),
        check(
            'bus-dir',
            -d $dir,
            "$dir exists",
            "There is no directory $dir",
            "It appears when the first VM with the D-Bus display starts after the node"
                . " booted, and a streaming container needs it at its own start: start such a VM,"
                . " then restart the container.",
        ),
        check(
            'uinput',
            -c $uinput,
            "$uinput exists (for Wolf's keyboard and mouse)",
            "There is no device $uinput, which Wolf's keyboard and mouse need",
            "Load the kernel module on the node, as root: modprobe uinput",
        ),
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
        push @checks, check(
            $type eq 'u' ? 'subuid' : 'subgid',
            !@missing,
            "$path lets root map the container's ids",
            "$path doesn't let root map all of the container's ids",
            @missing ? "Add to $path on the node, as root: $lines" : '',
        );
    }

    my $rules = udev_rules_dir();
    push @checks, check(
        'udev-rule',
        have_udev_rule($uid),
        "A udev rule gives Wolf's input devices to uid $uid",
        "No udev rule in $rules gives Wolf's input devices to uid $uid",
        "Without one the client's keyboard and mouse don't reach the VM. Put the rule from the"
            . " display reference ('On a node') in $rules with OWNER=\"$uid\", then run:"
            . " udevadm control --reload",
    );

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

# The streaming container $ctid of this node (as containers() has it), running; dies saying why not
sub streaming_container {
    my ($ctid) = @_;

    my ($ct) = grep { $_->{ctid} == $ctid } containers()->@*;
    die "CT $ctid is not a streaming container on this node (its configuration doesn't mount "
        . bus_dir() . ")
"
        if !$ct;
    die "CT $ctid is not running
" if !$ct->{running};
    return $ct;
}

# The command line of the container's wsh-wolf with @args, run inside the container
sub wsh_wolf_command {
    my ($ctid, @args) = @_;
    return ['pct', 'exec', $ctid, '--', 'wsh-wolf', @args];
}

# Runs the container's wsh-wolf with @$args (PVE::Tools::run_command's %param, noerr): its exit
# status. A sub, so the tests can point it elsewhere.
sub run_wsh_wolf {
    my ($ctid, $args, %param) = @_;
    return PVE::Tools::run_command(wsh_wolf_command($ctid, @$args), noerr => 1, %param);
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

# Containers with the same uid, for a text. Their IDs and uid are only named when the user may see
# them; a hidden container is never put together with others.
my sub ct_text {
    my (@cts) = @_;
    return "a streaming container you may not see" if !$cts[0]->{visible};
    my $ids = join(', ', map { $_->{ctid} } @cts);
    return "container $ids (its root is uid $cts[0]->{uid} on the node)" if @cts == 1;
    return "containers $ids (the root of each is uid $cts[0]->{uid} on the node, so all of them"
        . " get access together)";
}

# The issue of a VM whose bus refuses all containers, and whose dbus-display-uids has none of their
# uids ($cts, at least one). One container with access is enough, and 'qm set' replaces the whole
# list: every command keeps the uids the VM has and adds one, and only one of them is to be run.
my sub no_access_issue {
    my ($vmid, $cts, $next_uids) = @_;

    my %by_uid;
    push $by_uid{ $_->{uid} }->@*, $_ for grep { $_->{visible} } @$cts;
    my $hidden = grep { !$_->{visible} } @$cts;

    my @choices;
    for my $uid (sort { $a <=> $b } keys %by_uid) {
        my %uids = map { $_ => 1 } @$next_uids, $uid;
        my $value = join(';', sort { $a <=> $b } keys %uids);
        push @choices,
            [ct_text($by_uid{$uid}->@*), "qm set $vmid --dbus-display-uids '$value'"];
    }

    if (@choices + $hidden == 1) {
        my ($who, $command) = @choices ? $choices[0]->@* : ct_text($cts->[0]);
        my $fix =
            $command
            ? "On the node, as root: $command, then stop and start the VM if it runs."
            : "Someone who may see the container can tell its uid.";
        return issue(
            'error',
            "The VM's bus refuses $who: dbus-display-uids doesn't have the uid. $fix",
        );
    }

    my $text = "The VM's bus refuses "
        . scalar(@$cts)
        . " streaming containers: dbus-display-uids doesn't have their uids. One container with"
        . " access is enough, so choose one.";
    $text .=
        " Run only its command, on the node as root, then stop and start the VM if it runs."
        . " Each command replaces the whole list: it keeps the uids the list has now, but a"
        . " second command would remove the uid the first one added."
        if @choices;
    $text .= "\nFor $_->[0]:\n$_->[1]" for @choices;
    $text .= "\nContainers you may not see: $hidden. Someone who may see them can tell their uids."
        if $hidden;
    return issue('error', $text);
}

# The issues of a VM whose bus refuses the containers $refused and lets $allowed in
my sub refused_issues {
    my ($vmid, $refused, $allowed, $next_uids) = @_;

    # a running VM's bus doesn't have uids that were added after its start
    my %next = map { $_ => 1 } @$next_uids;
    my @stale = grep { $next{ $_->{uid} } } @$refused;
    my @missing = grep { !$next{ $_->{uid} } } @$refused;

    my $level = @$allowed ? 'info' : 'error';
    my @issues = map {
        issue(
            $level,
            "The VM's bus refuses "
                . ct_text($_)
                . ": it was started before dbus-display-uids had the uid. Stop and start the VM.",
        )
    } @stale;

    return @issues if !@missing;
    return no_access_issue($vmid, \@missing, $next_uids) if !@$allowed && !@stale;

    # One container with access is enough: no command for the others. One that only gets in as the
    # node's root isn't recommended, which is only said of those the user may see. When the user
    # may see none of those with access, the text is the same whatever they are, and doesn't say
    # that one is enough: it may be the node's root.
    my $why = "Another streaming container has access, and one is enough.";
    my @seen = grep { $_->{visible} } @$allowed;
    if (!@$allowed) {
        $why = "Another streaming container gets access when the VM is stopped and started, and"
            . " one is enough.";
    } elsif (!@seen) {
        $why = "A streaming container you may not see has access.";
    } elsif (!grep { $_->{uid} != 0 } @seen) {
        my $ids = join(', ', map { $_->{ctid} } @seen);
        $why =
            @seen == 1
            ? "Container $ids has access, but only because its root is root on the node."
            : "Containers $ids have access, but only because their root is root on the node.";
        $why .= " That isn't recommended: an unprivileged container with a uid range of its own"
            . " (lxc.idmap) is safer.";
    }
    push @issues, map { issue('info', "The VM's bus refuses " . ct_text($_) . ". $why") } @missing;
    return @issues;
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
    my @allowed = grep { $lets_in{ $_->{uid} } } @known;
    my @refused = grep { !$lets_in{ $_->{uid} } } @known;
    if (@known) {
        $row->{'uid-ok'} = @allowed ? 1 : 0;
        push @$issues, refused_issues($vmid, \@refused, \@allowed, $next->{uids});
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

# A VM a streaming container's Wolf may get an app for: on this node, not a template, with the D-Bus
# display now or at its next start. Dies saying why not.
sub assert_streamable_vm {
    my ($vmid) = @_;

    die "VM $vmid doesn't exist on this node
" if !vm_list()->{$vmid};
    my $conf = vm_config($vmid);
    die "VM $vmid is a template
" if PVE::QemuConfig->is_template($conf);
    my $now = display_settings($conf);
    my $next = display_settings(next_config($conf));
    die "VM $vmid has no D-Bus display (qm set $vmid --vga <type>,display=dbus)
"
        if $now->{display} ne 'dbus' && $next->{display} ne 'dbus';
    return;
}

# "<vmid>=<name>" of each VM of this node a streaming container's Wolf may get an app for (as
# assert_streamable_vm) that has a name, for the container's 'wsh-wolf names': its Wolf can only
# read a name from a running VM's bus, and can't read the VMs' configurations. A VM that can't be
# read is left out.
sub vm_names {
    return [] if !have_dbus_display();

    my @names;
    for my $vmid (sort { $a <=> $b } keys vm_list()->%*) {
        my $conf = eval { vm_config($vmid) };
        next if !$conf || PVE::QemuConfig->is_template($conf);
        my $name = $conf->{name};
        next if !defined($name) || $name eq '' || $name eq "vm$vmid";
        next if display_settings($conf)->{display} ne 'dbus'
            && display_settings(next_config($conf))->{display} ne 'dbus';
        push @names, "$vmid=$name";
    }
    return \@names;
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
