#!/usr/bin/perl

# PVE::WshStreaming and PVE::API2::WshStreaming against PVE's own modules (configuration parsers,
# schema checks and permissions) with configurations and files made here; no node, no guests.
# Needs a qemu-server with dbus-display-uids. test.sh runs it against the installed package; from a
# checkout: perl -I packages/wsh-streaming/perl -I <patched qemu-server>/src tests/streaming.t

use strict;
use warnings;

use File::Temp qw(tempdir);
use IO::Socket::UNIX;
use JSON;
use Socket qw(SOCK_STREAM);
use Test::More;

use PVE::JSONSchema;
use PVE::RPCEnvironment;

use PVE::API2::WshStreaming;
use PVE::CLI::wsh_streaming;

my $ws = 'PVE::WshStreaming';
my $dd = 'PVE::QemuServer::DBusDisplay';

ok(PVE::WshStreaming::have_dbus_display(), 'qemu-server with dbus-display-uids')
    or BAIL_OUT('needs a qemu-server with dbus-display-uids');

my $tmp = tempdir(CLEANUP => 1);
mkdir "$tmp/$_" or die "$tmp/$_: $!\n" for qw(bus conf rules);

my sub write_file {
    my ($name, $text) = @_;
    open(my $fh, '>', "$tmp/$name") or die "$tmp/$name: $!\n";
    print $fh $text;
    close($fh) or die "$tmp/$name: $!\n";
}

our (%ct_raw, %vm_raw, %running);
{
    no warnings qw(redefine once);
    no strict 'refs'; ## no critic (ProhibitNoStrict)
    *{"${ws}::uinput_path"} = sub { return '/dev/null' };
    *{"${ws}::subid_path"} = sub { return "$tmp/sub$_[0]id" };
    *{"${ws}::udev_rules_dir"} = sub { return "$tmp/rules" };
    *{"${ws}::ct_list"} = sub { return { map { $_ => {} } keys %ct_raw } };
    *{"${ws}::vm_list"} = sub { return { map { $_ => {} } keys %vm_raw } };
    *{"${ws}::ct_running"} = sub { return $running{ $_[0] } ? 1 : 0 };
    *{"${ws}::vm_running"} = sub { return $running{ $_[0] } ? 1 : 0 };
    *{"${ws}::ct_config"} = sub {
        my ($id) = @_;
        die "no configuration\n" if !defined($ct_raw{$id});
        return PVE::LXC::Config::parse_pct_config("/lxc/$id.conf", $ct_raw{$id});
    };
    *{"${ws}::vm_config"} = sub {
        my ($id) = @_;
        die "no configuration\n" if !defined($vm_raw{$id});
        return PVE::QemuServer::parse_vm_config("/qemu-server/$id.conf", $vm_raw{$id});
    };
    *{"${dd}::socket_dir"} = sub { return "$tmp/bus" };
    *{"${dd}::config_dir"} = sub { return "$tmp/conf" };
}

my sub ct_conf {
    my ($raw) = @_;
    return PVE::LXC::Config::parse_pct_config('/lxc/150.conf', $raw);
}

my sub texts {
    my ($row) = @_;
    return join("\n", map { "$_->{level}: $_->{text}" } $row->{issues}->@*);
}

my $mount = "lxc.mount.entry: /run/wsh-dbus-display srv/wsh-dbus-display none bind,create=dir 0 0\n";
my $idmap = "lxc.idmap: u 0 300000 65536\nlxc.idmap: g 0 300000 65536\n";

subtest 'the directory of the buses' => sub {
    for my $path (
        '/run/wsh-dbus-display',
        '/run/wsh-dbus-display/',
        '//run/./wsh-dbus-display',
        '/var/run/wsh-dbus-display',
    ) {
        is(PVE::WshStreaming::is_bus_dir($path), 1, $path);
    }
    for my $path (
        undef,
        '',
        'run/wsh-dbus-display',
        '/run',
        '/run/wsh-dbus-display/100.sock',
        '/run/wsh-dbus-display2',
        '/run/../run/wsh-dbus-display',
        '/var/var/run/wsh-dbus-display',
        "/run/wsh-dbus-display\n",
    ) {
        is(PVE::WshStreaming::is_bus_dir($path), 0, 'not ' . ($path // 'undef'));
    }
};

subtest 'which container is a streaming container' => sub {
    my $key = sub { return PVE::WshStreaming::bus_mount_key(ct_conf($_[0])) };
    is($key->($mount), 'lxc.mount.entry', 'the recipe');
    is(
        $key->("lxc.mount.entry: /dev/input dev/input none bind 0 0\n$mount"),
        'lxc.mount.entry',
        'not the first entry',
    );
    is($key->($mount =~ s/bind,/rbind,/r), 'lxc.mount.entry', 'rbind');
    is($key->("mp1: /run/wsh-dbus-display,mp=/srv/wsh-dbus-display\n"), 'mp1', 'a bind mount point');
    is($key->("hostname: plain\n"), undef, 'none');
    is($key->("mp0: local:150/vm-150-disk-1.raw,mp=/srv,size=1G\n"), undef, 'a volume');
    is($key->($mount =~ s/bind,/ro,/r), undef, 'not a bind mount');
    is($key->("lxc.mount.entry: /run/wsh-dbus-display\n"), undef, 'an incomplete entry');
    is($key->("hostname: plain\n\n[snap]\n$mount"), undef, 'only in a snapshot');
};

subtest "the uid of a container's root" => sub {
    my $uid = sub { return eval { PVE::WshStreaming::ct_root_uid(ct_conf($_[0])) } };
    is($uid->("unprivileged: 1\n$idmap"), 300000, 'lxc.idmap');
    is($uid->("unprivileged: 1\n"), 100000, 'the default mapping');
    is($uid->("hostname: p\n"), 0, 'privileged');
    is(
        $uid->(
            "unprivileged: 1\nlxc.idmap: u 1000 1000 1\nlxc.idmap: g 0 400000 65536\n"
                . "lxc.idmap: u 0 300000 1000\nlxc.idmap: u 1001 301001 64535\n"
        ),
        300000,
        'several lines, the group mapping not taken for it',
    );

    my %unknown = (
        "lxc.idmap: u 1 300001 65535\n" => qr/no lxc.idmap line maps/,
        "lxc.idmap: g 0 300000 65536\n" => qr/no lxc.idmap line maps/,
        "lxc.idmap: u 0 300000 1\nlxc.idmap: u 0 400000 1\n" => qr/several lxc.idmap lines/,
        "lxc.idmap: u 0 x 65536\n" => qr/can't read/,
        "lxc.idmap: u 0 -1 65536\n" => qr/can't read/,
        "lxc.idmap: u 0 300000\n" => qr/can't read/,
        "lxc.idmap: u 0 300000 0\n" => qr/out of range/,
        "lxc.idmap: u 0 4294967295 1\n" => qr/out of range/,
        "lxc.idmap: u 0 99999999999 1\n" => qr/can't read/,
    );
    for my $lines (sort keys %unknown) {
        is($uid->("unprivileged: 1\n$lines"), undef, 'unknown: ' . $lines =~ s/\n/; /gr);
        like($@, $unknown{$lines}, '  and why');
    }
};

subtest 'ranges and rules on the node' => sub {
    my $cover = sub { return PVE::WshStreaming::ranges_cover(@_) };
    is($cover->([], 300000, 65536), 0, 'no range');
    is($cover->([[300000, 65536]], 300000, 65536), 1, 'the same range');
    is($cover->([[300000, 65535]], 300000, 65536), 0, 'one too few');
    is($cover->([[300001, 65536]], 300000, 65536), 0, 'starts too late');
    is($cover->([[332768, 32768], [300000, 32768]], 300000, 65536), 1, 'two adjacent ranges');
    is($cover->([[300000, 100], [300200, 70000]], 300000, 65536), 0, 'a gap');

    write_file('subuid', "root:100000:65536\nalice:300000:65536\nroot:bad:1\n\nroot:400000:65536\n");
    is_deeply(
        PVE::WshStreaming::root_subids('u'),
        [[100000, 65536], [400000, 65536]],
        "only root's lines",
    );
    is_deeply(PVE::WshStreaming::root_subids('g'), [], 'no file');

    my $rule = 'SUBSYSTEM=="input", KERNEL=="event*", ATTRS{name}=="Wolf *", OWNER="300000"';
    is(PVE::WshStreaming::have_udev_rule(300000), 0, 'no rule');
    write_file('rules/90-x.rules', "# $rule\n");
    is(PVE::WshStreaming::have_udev_rule(300000), 0, 'a commented rule');
    write_file('rules/90-x.rules', "$rule, MODE=\"0660\"\n");
    is(PVE::WshStreaming::have_udev_rule(300000), 1, 'the rule');
    is(PVE::WshStreaming::have_udev_rule(30000), 0, 'another uid');
    write_file('rules/90-x.rules', $rule =~ s/, OWNER/, \\\n OWNER/r . "\n");
    is(PVE::WshStreaming::have_udev_rule(300000), 1, 'over two lines');
    unlink "$tmp/rules/90-x.rules";
    unlink "$tmp/subuid";
};

subtest "the node's checks" => sub {
    my ($dir, $uinput, $supported) = ("$tmp/bus", '/dev/null', 1);
    no warnings 'redefine';
    local *PVE::WshStreaming::bus_dir = sub { return $dir };
    local *PVE::WshStreaming::uinput_path = sub { return $uinput };
    local *PVE::WshStreaming::have_dbus_display = sub { return $supported };
    my $checks = sub {
        return [map { [$_->@{qw(id ok text)}] } PVE::WshStreaming::node_checks()->@*];
    };
    is_deeply(
        $checks->(),
        [
            ['qemu-server', 1, 'qemu-server has the D-Bus display and dbus-display-uids'],
            ['bus-dir', 1, "$tmp/bus exists"],
            ['uinput', 1, "/dev/null exists (for Wolf's keyboard and mouse)"],
        ],
        'passed: what is there',
    );
    # a directory isn't the device
    ($dir, $uinput, $supported) = ("$tmp/none", "$tmp/conf", 0);
    is_deeply(
        $checks->(),
        [
            ['qemu-server', 0, 'qemu-server lacks the D-Bus display or dbus-display-uids'],
            ['bus-dir', 0, "There is no directory $tmp/none"],
            [
                'uinput',
                0,
                "There is no device $tmp/conf, which Wolf's keyboard and mouse need",
            ],
        ],
        'failed: what is missing',
    );
};

subtest "a container's checks" => sub {
    local %ct_raw = (150 => "unprivileged: 1\n$mount$idmap");
    my $texts = sub {
        return [map { $_->{text} } PVE::WshStreaming::containers()->[0]->{checks}->@*];
    };
    is_deeply(
        $texts->(),
        [
            "$tmp/subuid doesn't let root map all of the container's ids",
            "$tmp/subgid doesn't let root map all of the container's ids",
            "No udev rule in $tmp/rules gives Wolf's input devices to uid 300000",
        ],
        'failed: what is wrong',
    );
    write_file("sub${_}id", "root:300000:65536\n") for qw(u g);
    write_file('rules/90-x.rules', "ATTRS{name}==\"Wolf *\", OWNER=\"300000\"\n");
    is_deeply(
        $texts->(),
        [
            "$tmp/subuid lets root map the container's ids",
            "$tmp/subgid lets root map the container's ids",
            "A udev rule gives Wolf's input devices to uid 300000",
        ],
        'passed: what is there',
    );
    unlink map { "$tmp/$_" } qw(subuid subgid rules/90-x.rules);
};

subtest 'containers' => sub {
    local %ct_raw = (
        150 => "hostname: wolf\nunprivileged: 1\n$mount$idmap",
        151 => "unprivileged: 1\n$mount",
        152 => "hostname: priv\n$mount",
        153 => "hostname: odd\nunprivileged: 1\n${mount}lxc.idmap: u 5 300000 1\n",
        154 => "hostname: plain\nunprivileged: 1\n",
        155 => undef,
    );
    local %running = (150 => 1);
    my $warned = '';
    my $cts = do {
        local $SIG{__WARN__} = sub { $warned .= $_[0] };
        PVE::WshStreaming::containers();
    };
    like($warned, qr/CT 155: no configuration/, 'a vanished container is skipped');
    is_deeply([map { $_->{ctid} } @$cts], [150 .. 153], 'all matches, by ID');
    my %ct = map { $_->{ctid} => $_ } @$cts;
    is($ct{150}->{uid}, 300000, 'custom mapping');
    is($ct{150}->{running}, 1, 'running');
    is($ct{150}->{hostname}, 'wolf', 'host name');
    is_deeply(
        [map { "$_->{id}=$_->{ok}" } $ct{150}->{checks}->@*],
        ['subuid=0', 'subgid=0', 'udev-rule=0'],
        'its checks',
    );
    like($ct{150}->{checks}->[0]->{fix}, qr/root:300000:65536/, 'the missing line is named');
    is(scalar($ct{150}->{issues}->@*), 0, 'no issue');

    is($ct{151}->{uid}, 100000, 'default mapping');
    is($ct{151}->{hostname}, 'CT151', 'no host name');
    like(texts($ct{151}), qr/^warning: .*default mapping/, 'the shared uid is a warning');
    is_deeply([map { $_->{id} } $ct{151}->{checks}->@*], ['udev-rule'], 'no idmap to check');

    is($ct{152}->{uid}, 0, 'privileged');
    like(texts($ct{152}), qr/^warning: Its root is root on the node/, 'a warning');
    is_deeply($ct{152}->{checks}, [], 'nothing to check');

    ok(!exists($ct{153}->{uid}), 'unknown uid: none given');
    like(texts($ct{153}), qr/^error: .*unknown: no lxc.idmap line/, 'and an error');
};

# A VM's row; $bus: the uids of its running bus (undef: no bus)
my sub row {
    my ($raw, %opts) = @_;
    my $conf = PVE::QemuServer::parse_vm_config('/qemu-server/101.conf', $raw);
    my $listener;
    if ($opts{bus}) {
        $listener = IO::Socket::UNIX->new(
            Type => SOCK_STREAM,
            Local => "$tmp/bus/101.sock",
            Listen => 1,
        ) or die "socket: $!\n";
        write_file('conf/101.dbus-display.conf', PVE::QemuServer::DBusDisplay::bus_config($opts{bus}));
    }
    my $row = PVE::WshStreaming::vm_row(101, $conf, $opts{running}, $opts{cts} // [], $opts{all});
    unlink "$tmp/bus/101.sock", "$tmp/conf/101.dbus-display.conf";
    return $row;
}

my $ct150 = { ctid => 150, uid => 300000, visible => 1 };
my $ct151 = { ctid => 151, uid => 400000, visible => 1 };
my $sound = "audio0: device=AC97,driver=dbus\n";
my $dbus = "name: win98\nvga: std,display=dbus\n$sound";

subtest 'which VMs are listed' => sub {
    is(row("name: plain\nvga: std\n"), undef, 'not a VM without the D-Bus display');
    my $row = row("name: plain\nvga: std\n", all => 1, cts => [$ct150]);
    is($row->{display}, 'vnc', 'unless all are asked for');
    is_deeply($row->{issues}, [], 'which is no issue');
    ok(!exists($row->{'uid-ok'}), 'and has no uid-ok');
    is(row("memory: 512\n", all => 1)->{name}, 'VM 101', 'no name');
    $row = row("vga: std\ndbus-display-uids: 300000\n");
    like(texts($row), qr/^error: The VM can't start like this: dbus-display-uids needs/, 'uids only');
    $row = row("vga: std\n$sound");
    like(texts($row), qr/^error: The VM can't start like this: audio0: driver 'dbus'/, 'sound only');
    $row = row("vga: std,mesa=1,mesa-display=dbus\n$sound");
    is_deeply([$row->@{qw(display gl)}], ['dbus', 1], 'mesa-display=dbus is D-Bus with GL');
};

subtest 'uids of a VM and its bus' => sub {
    my $row = row($dbus);
    is_deeply($row->{issues}, [], 'without a container: nothing to say about uids');
    ok(!exists($row->{'uid-ok'}), 'no uid-ok');

    $row = row($dbus, cts => [$ct150]);
    is($row->{'uid-ok'}, 0, 'the uid is missing');
    like(
        texts($row),
        qr/^error: .*refuses container 150 .*300000.*qm set 101 --dbus-display-uids '300000'/,
        'an error with the command',
    );
    $row = row("${dbus}dbus-display-uids: 500000;100000\n", cts => [$ct150]);
    like(texts($row), qr/--dbus-display-uids '100000;300000;500000'/, 'the other uids are kept');
    is_deeply($row->{uids}, [100000, 500000], 'the uids it has');

    $row = row($dbus, cts => [{ %$ct150, visible => 0 }]);
    is($row->{'uid-ok'}, 0, 'a container the user may not see: refused as well');
    unlike(texts($row), qr/150|300000/, 'without its ID and uid');
    like(texts($row), qr/a streaming container you may not see/, 'and said so');

    $row = row("${dbus}dbus-display-uids: 300000\n", cts => [$ct150]);
    is($row->{'uid-ok'}, 1, 'the uid is there');
    is_deeply($row->{issues}, [], 'no issue');
    $row = row("${dbus}dbus-display-uids: 3000\n", cts => [$ct150]);
    is($row->{'uid-ok'}, 0, 'part of the uid is another uid');

    is(row($dbus, cts => [{ %$ct150, uid => 0 }])->{'uid-ok'}, 1, 'a privileged container');
    ok(!exists(row($dbus, cts => [{ ctid => 153 }])->{'uid-ok'}), 'unknown uid: not judged');

    $row = row("${dbus}dbus-display-uids: 300000\n", cts => [$ct150, $ct151]);
    is($row->{'uid-ok'}, 1, 'two containers, one let in');
    like(texts($row), qr/\Ainfo: .*refuses container 151[^\n]*\z/, 'the other is only a note');
    unlike(texts($row), qr/qm set/, 'and needs no command');
};

# The suggested commands: one for each of the new uids ($new, in this order), each with all of the
# VM's uids ($old) and exactly that new one, in numerical order and each once
my sub commands_ok {
    my ($row, $old, $new, $name) = @_;

    my $text = texts($row);
    my @values = $text =~ m/\bqm set 101 --dbus-display-uids '(\d+(?:;\d+)*)'/g;
    my $count = () = $text =~ m/qm set/g;
    is($count, scalar(@$new), "$name: commands");
    is(scalar(@values), $count, "$name: each can be read");

    my %is_old = map { $_ => 1 } @$old;
    my @added;
    for my $value (@values) {
        my @uids = split(/;/, $value);
        is_deeply(\@uids, PVE::QemuServer::DBusDisplay::parse_uids($value), "$name: sorted, once");
        my %has = map { $_ => 1 } @uids;
        is_deeply([grep { !$has{$_} } @$old], [], "$name: '$value' keeps the VM's uids");
        my @add = grep { !$is_old{$_} } @uids;
        is(scalar(@add), 1, "$name: '$value' adds one uid");
        push @added, @add;
    }
    is_deeply(\@added, $new, "$name: the uids added");
}

my sub levels {
    my ($row) = @_;
    return [map { $_->{level} } $row->{issues}->@*];
}

subtest 'several containers' => sub {
    my $ct152 = { ctid => 152, uid => 9000, visible => 1 };
    my $ct153 = { ctid => 153, visible => 1 };
    my $ct154 = { ctid => 154, uid => 300000, visible => 1 };
    my $priv = { ctid => 160, uid => 0, visible => 1 };
    my $hide = sub { return { $_[0]->%*, visible => 0 } };
    my $with = sub { return "${dbus}dbus-display-uids: $_[0]\n" };

    # none refused
    commands_ok(row($dbus), [], [], 'no container');
    commands_ok(row($with->('300000'), cts => [$ct150]), [300000], [], 'none refused');
    my $row = row($with->('300000;400000'), cts => [$ct150, $ct151]);
    is_deeply($row->{issues}, [], 'both let in: no issue');

    # none let in
    for my $old ([], [500000], [8, 9000000, 500000]) {
        my $conf = @$old ? $with->(join(';', @$old)) : $dbus;
        my $name = scalar(@$old) . ' uids before';

        $row = row($conf, cts => [$ct150]);
        is_deeply(levels($row), ['error'], "$name, one refused: an error");
        commands_ok($row, $old, [300000], "$name, one refused");
        unlike(texts($row), qr/choose/, 'nothing to choose');

        $row = row($conf, cts => [$ct150, $ct151]);
        is($row->{'uid-ok'}, 0, "$name, two refused");
        is_deeply(levels($row), ['error'], 'one error for both');
        commands_ok($row, $old, [300000, 400000], "$name, two refused");
        like(
            texts($row),
            qr/refuses 2 streaming .* choose one\. Run only its command.* replaces the whole list/,
            'one to choose, and why only one',
        );
        like(
            texts($row),
            qr/^For container 151 \(its root is uid 400000 on the node\):\nqm set 101 [^\n]*'$/m,
            'each with its command on a line of its own',
        );

        $row = row($conf, cts => [$ct150, $ct151, $ct152]);
        is_deeply(levels($row), ['error'], "$name, three refused: one error");
        commands_ok($row, $old, [9000, 300000, 400000], "$name, three refused");
    }
    commands_ok(row($with->('7;7,500000'), cts => [$ct150]), [7, 500000], [300000], 'a uid twice');

    # some let in: nothing to fix
    $row = row($with->('300000;500000'), cts => [$ct150, $ct151, $ct152]);
    is($row->{'uid-ok'}, 1, 'one of three let in');
    is_deeply(levels($row), ['info', 'info'], 'the others are notes');
    commands_ok($row, [300000, 500000], [], 'one of three let in');
    like(
        texts($row),
        qr/container 151 \(.*\)\. Another streaming container has access, and one is enough\.$/m,
        'and why',
    );
    $row = row($with->('9000;300000'), cts => [$ct150, $ct151, $ct152]);
    is_deeply(levels($row), ['info'], 'two of three let in');
    commands_ok($row, [9000, 300000], [], 'two of three let in');

    # containers the user may not see are neither named nor is their uid given
    my $hidden = qr/\b(?:150|151|160|300000|400000)\b/;
    $row = row($with->('500000'), cts => [$hide->($ct150)]);
    commands_ok($row, [500000], [], 'one refused, hidden');
    $row = row($with->('500000'), cts => [$hide->($ct150), $hide->($ct151)]);
    is_deeply(levels($row), ['error'], 'two refused, both hidden: one error');
    commands_ok($row, [500000], [], 'two refused, both hidden');
    like(texts($row), qr/refuses 2 streaming.*\nContainers you may not see: 2\./, 'only how many');
    unlike(texts($row), qr/$hidden|Run only/, 'not named, and no command to run');
    $row = row($with->('500000'), cts => [$hide->($ct150), $hide->($ct151), $ct152]);
    commands_ok($row, [500000], [9000], 'three refused, two hidden');
    like(texts($row), qr/choose one.*\nContainers you may not see: 2\./s, 'the two are counted');
    unlike(texts($row), $hidden, 'but not named');
    $row = row($with->('500000'), cts => [$hide->($ct150), $ct154]);
    commands_ok($row, [500000], [300000], 'a hidden one with the uid of another');
    unlike(texts($row), qr/\b150\b|together/, 'which is not told');
    $row = row($with->('300000'), cts => [$hide->($ct150), $ct152]);
    is_deeply(levels($row), ['info'], 'a hidden one is let in');
    commands_ok($row, [300000], [], 'a hidden one is let in');
    unlike(texts($row), $hidden, 'and not named');

    # root on the node gets in everywhere, which isn't recommended
    $row = row($with->('500000'), cts => [$priv]);
    is_deeply([$row->{'uid-ok'}, $row->{issues}], [1, []], 'only a privileged one');
    $row = row($with->('500000'), cts => [$ct150, $ct151, $priv]);
    is($row->{'uid-ok'}, 1, 'a privileged one and two refused');
    is_deeply(levels($row), ['info', 'info'], 'two notes');
    commands_ok($row, [500000], [], 'a privileged one and two refused');
    like(
        texts($row),
        qr/^info: .* Container 160 has access, but only because .* isn't recommended/,
        'said not to be recommended',
    );
    unlike(texts($row), qr/is enough/, 'nor said to be enough');
    $row = row($dbus, cts => [$ct150, $priv, { %$priv, ctid => 161 }]);
    like(texts($row), qr/Containers 160, 161 have access, but only/, 'two privileged ones');
    $row = row($with->('300000'), cts => [$ct150, $ct151, $priv]);
    like(texts($row), qr/Another streaming container has access/, 'and one let in by its uid');
    unlike(texts($row), qr/recommended/, 'without that note');
    $row = row($dbus, cts => [$ct152, $hide->($priv)]);
    is_deeply(levels($row), ['info'], 'a hidden privileged one');
    commands_ok($row, [], [], 'a hidden privileged one');
    unlike(texts($row), qr/\b160\b|root on the node|recommended|uid 0\b/, 'which is not told');

    # when all with access are hidden, the text doesn't tell which kind they are, nor that one is
    # enough
    my $neutral = "info: The VM's bus refuses container 152 (its root is uid 9000 on the node)."
        . " A streaming container you may not see has access.";
    my %all_hidden = (
        'privileged' => [$hide->($priv)],
        'unprivileged' => [$hide->($ct150)],
        'of both kinds' => [$hide->($ct150), $hide->($priv)],
    );
    for my $kind (sort keys %all_hidden) {
        $row = row($with->('300000'), cts => [$ct152, $all_hidden{$kind}->@*]);
        is($row->{'uid-ok'}, 1, "only hidden ones have access, $kind");
        is(texts($row), $neutral, 'the same text');
    }
    $row = row($with->('300000'), cts => [$hide->($ct152), $hide->($priv)]);
    is(
        texts($row),
        "info: The VM's bus refuses a streaming container you may not see."
            . " A streaming container you may not see has access.",
        'the refused one is hidden, too',
    );

    # with a mix, the text only depends on those the user may see
    for my $other ($hide->($priv), $hide->({ %$ct151, uid => 500000 })) {
        $row = row($with->('300000;500000'), cts => [$ct152, $ct150, $other]);
        is_deeply(levels($row), ['info'], 'a visible unprivileged one and a hidden one');
        like(texts($row), qr/Another streaming container has access, and one is enough\.$/, 'why');
        commands_ok($row, [300000, 500000], [], 'a visible unprivileged one and a hidden one');

        $row = row($with->('500000'), cts => [$ct152, { %$priv, ctid => 161 }, $other]);
        is_deeply(levels($row), ['info'], 'a visible privileged one and a hidden one');
        like(texts($row), qr/Container 161 has access, but only .* isn't recommended/, 'why');
        unlike(texts($row), qr/is enough|\b151\b|\b160\b/, 'nothing about the hidden one');
        commands_ok($row, [500000], [], 'a visible privileged one and a hidden one');
    }

    # an unknown uid can't be judged or added
    $row = row($with->('500000'), cts => [$ct153]);
    commands_ok($row, [500000], [], 'an unknown uid');
    $row = row($with->('500000'), cts => [$ct150, $ct153]);
    commands_ok($row, [500000], [300000], 'an unknown uid and one refused');
    unlike(texts($row), qr/153|choose/, 'only the known one counts');

    # the same uid twice: one command, which lets both in
    $row = row($with->('500000'), cts => [$ct150, $ct154]);
    is_deeply(levels($row), ['error'], 'two with the same uid: one error');
    commands_ok($row, [500000], [300000], 'two with the same uid');
    like(texts($row), qr/containers 150, 154 \(.* get access together\)/, 'both get access');
    $row = row($with->('500000'), cts => [$ct150, $ct154, $ct151]);
    commands_ok($row, [500000], [300000, 400000], 'and one with another uid');
    like(texts($row), qr/^For containers 150, 154 \(.* access together\):$/m, 'said there too');
    $row = row($with->('300000'), cts => [$ct150, $ct154]);
    is_deeply([$row->{'uid-ok'}, $row->{issues}], [1, []], 'both let in by the uid');

    # a running bus has the uids from its start
    my $cts = [$ct150, $ct151];
    $row = row($with->('500000'), running => 1, bus => [500000], cts => $cts);
    commands_ok($row, [500000], [300000, 400000], 'running, two refused');
    $row = row($with->('300000'), running => 1, bus => [], cts => $cts);
    is_deeply(levels($row), ['error', 'info'], 'running, one was added since');
    commands_ok($row, [300000], [], 'running, one was added since');
    like(texts($row), qr/^error: .*container 150 .*started before .* Stop and start/, 'a restart');
    like(
        texts($row),
        qr/^info: .*container 151 .* gets access when the VM is stopped and started/m,
        'which is enough',
    );
    $row = row($with->('300000;400000'), running => 1, bus => [300000], cts => $cts);
    is_deeply(levels($row), ['info'], 'running, another one was added since');
    like(texts($row), qr/container 151 .*started before .* Stop and start/, 'with its own text');
    $row = row($with->('300000'), running => 1, bus => [], cts => [$hide->($ct150), $ct152]);
    is_deeply(levels($row), ['error', 'info'], 'a hidden one was added since');
    unlike(texts($row), qr/$hidden|qm set/, 'not named, and no command');

    # pending changes: the commands start from what the VM's next start uses
    my $pending = $with->('500000') . "\n[PENDING]\n";
    my %run = (running => 1, bus => [500000], cts => $cts);
    $row = row("${pending}dbus-display-uids: 7;600000\n", %run);
    like(texts($row), qr/^warning: Pending changes \(dbus-display-uids\)/, 'pending uids');
    commands_ok($row, [7, 600000], [300000, 400000], 'pending uids');
    $row = row("${pending}dbus-display-uids: 300000;500000\n", %run);
    is_deeply(levels($row), ['warning', 'error', 'info'], "a container's uid is pending");
    commands_ok($row, [300000, 500000], [], "a container's uid is pending");
    $row = row("${pending}delete: dbus-display-uids\n", %run);
    commands_ok($row, [], [300000, 400000], 'uids pending deletion');
    $row = row("${pending}dbus-display-uids: 600000\n", cts => [$ct150]);
    commands_ok($row, [600000], [300000], 'pending uids of a stopped VM');
};

subtest 'a running VM' => sub {
    my $conf = "${dbus}dbus-display-uids: 300000\n";
    my $row = row($conf, running => 1, bus => [300000], cts => [$ct150]);
    is_deeply([$row->@{qw(running socket uid-ok)}], [1, 1, 1], 'its bus lets the container in');
    is_deeply($row->{issues}, [], 'no issue');

    $row = row($conf, running => 1, bus => [], cts => [$ct150]);
    is($row->{'uid-ok'}, 0, 'a bus from before the uid was added');
    like(texts($row), qr/started before dbus-display-uids had the uid\. Stop and start/, 'why');

    $row = row($conf, running => 1, cts => [$ct150]);
    is($row->{socket}, 0, 'no bus');
    like(texts($row), qr/^error: The VM runs, but its bus isn't there/, 'an error');

    $row = row($conf, bus => [300000], cts => [$ct150]);
    is($row->{socket}, 0, "a stopped VM's leftover socket doesn't count");

    $row = row(
        "$dbus\n[PENDING]\ndbus-display-uids: 300000\n",
        running => 1,
        bus => [],
        cts => [$ct150],
    );
    is($row->{'uid-ok'}, 0, 'the uid is only pending');
    like(texts($row), qr/warning: Pending changes \(dbus-display-uids\)/, 'said so');
    unlike(texts($row), qr/qm set/, 'not told to set it again');

    $row = row("name: x\nvga: std\n\n[PENDING]\nvga: std,display=dbus\n", running => 1);
    is($row->{display}, 'vnc', 'a pending D-Bus display is listed with what runs');
    like(texts($row), qr/\Awarning: Pending changes \(vga\)[^\n]*\z/, 'as pending');

    $row = row("name: x\nvga: std\n\n[PENDING]\nvga: std,display=dbus\n");
    is($row->{display}, 'dbus', 'a stopped VM starts with its pending changes');
    $row = row("$conf\n[PENDING]\ndelete: dbus-display-uids\n", cts => [$ct150]);
    is($row->{'uid-ok'}, 0, 'and without those pending deletion');
};

subtest 'sound and bad values' => sub {
    like(texts(row("vga: std,display=dbus\n")), qr/^info: No audio device/, 'no sound device');
    like(
        texts(row("vga: std,display=dbus\naudio0: device=AC97\n")),
        qr/^info: The audio driver is 'spice', not 'dbus'/,
        'another driver',
    );
    like(
        texts(row("vga: qxl,display=dbus\n$sound")),
        qr/^error: The VM can't start like this: vga: the D-Bus display needs one of the types/,
        "a type the D-Bus display can't show",
    );

    # what the configuration's parser lets through isn't up to this package: hand it over directly
    my $bad = sub {
        my ($conf) = @_;
        my $warned = '';
        local $SIG{__WARN__} = sub { $warned .= $_[0] };
        my $row = PVE::WshStreaming::vm_row(101, $conf, 1, [$ct150], 0);
        is($warned, '', 'no warning in the log');
        return texts($row);
    };
    like($bad->({ vga => 'std,display=bogus' }), qr/^error: Can't read 'vga': /, 'vga');
    like($bad->({ audio0 => 'device=bogus' }), qr/^error: Can't read 'audio0': /, 'audio0');
    like(
        $bad->({ vga => 'std,display=dbus', 'dbus-display-uids' => '1;<b>x</b>' }),
        qr/^error: Can't read 'dbus-display-uids': /,
        'dbus-display-uids',
    );
    like($bad->({ 'dbus-display-uids' => '0' }), qr/out of range/, 'uid 0');
};

# The API with PVE's permission checks and schemas. The privileges are custom roles.
my $usercfg = "$tmp/user.cfg";
write_file('user.cfg', <<'EOF');
user:node@pve:1:0:::::
user:some@pve:1:0:::::
user:guests@pve:1:0:::::
user:admin@pve:1:0:::::
role:NodeAudit:Sys.Audit:
role:GuestAudit:VM.Audit:
acl:1:/nodes/pve:node@pve:NodeAudit:
acl:1:/nodes/pve:some@pve:NodeAudit:
acl:1:/vms/101:some@pve:GuestAudit:
acl:1:/vms/150:some@pve:GuestAudit:
acl:1:/vms:guests@pve:GuestAudit:
acl:1:/:admin@pve:Administrator:
EOF
my $rpcenv = PVE::RPCEnvironment->init('cli');
$rpcenv->init_request(userconfig => $usercfg);

my sub call {
    my ($user, $name, %param) = @_;
    my $info = PVE::API2::WshStreaming->map_method_by_name($name);
    my $param = { node => 'pve', %param };
    $rpcenv->set_user($user);
    $rpcenv->check_api2_permissions($info->{permissions}, $user, $param);
    my $res = PVE::API2::WshStreaming->handle($info, $param);
    PVE::JSONSchema::validate($res, $info->{returns}, "$name: result doesn't match its schema\n");
    return $res;
}

subtest 'the API and its permissions' => sub {
    local %ct_raw = (
        150 => "hostname: wolf\nunprivileged: 1\n$mount$idmap",
        151 => "hostname: other\nunprivileged: 1\n$mount" . $idmap =~ s/300000/400000/gr,
    );
    local %vm_raw = (
        101 => $dbus,
        102 => "name: second\nvga: std,display=dbus\ndbus-display-uids: 500000\n",
        103 => "name: plain\nvga: std\n",
        104 => "${dbus}template: 1\n",
        105 => undef,
    );

    for my $method (qw(POST PUT DELETE)) {
        for my $path ('', 'status', 'vms', 'vms/101') {
            my ($handler, $info) = PVE::API2::WshStreaming->find_handler($method, $path, {});
            ok(!$info, "no $method on '$path'");
        }
    }
    for my $name (qw(index status vms)) {
        my $info = PVE::API2::WshStreaming->map_method_by_name($name);
        is($info->{method}, 'GET', "$name: GET");
        is($info->{proxyto}, 'node', "$name: answered by the node");
        is(!!$info->{protected}, $name eq 'vms', "$name: root only where it has to be");
        for my $user ('guests@pve', 'nobody@pve') {
            eval { call($user, $name) };
            like($@, qr/permission/i, "$name: refused to $user");
        }
        eval { call('node@pve', $name, node => 'other') };
        like($@, qr/permission/i, "$name: refused on another node");
        eval { call('node@pve', $name, bogus => 1) };
        like($@, qr/bogus|verification failed/i, "$name: refuses an unknown parameter");
    }

    is_deeply(call('node@pve', 'index'), [{ name => 'status' }, { name => 'vms' }], 'index');

    my $status = call('node@pve', 'status');
    is($status->{'api-version'}, 1, 'the API version');
    is($status->{supported}, 1, 'supported');
    is($status->{'wolf-config'}, 'manual', "Wolf's configuration isn't managed");
    is_deeply($status->{containers}, [], 'no VM.Audit: no container');
    is($status->{'hidden-containers'}, 2, 'only how many');
    is_deeply(
        [map { $_->{id} } $status->{checks}->@*],
        ['qemu-server', 'bus-dir', 'uinput'],
        "the node's checks",
    );
    $status = call('some@pve', 'status');
    is_deeply([map { $_->{ctid} } $status->{containers}->@*], [150], 'VM.Audit on one');
    is($status->{'hidden-containers'}, 1, 'one hidden');
    is(scalar(call('root@pam', 'status')->{containers}->@*), 2, 'root sees both');
    is(call('root@pam', 'status')->{'can-manage'}, 1, 'root may manage Wolf');
    is(call('some@pve', 'status')->{'can-manage'}, 0, 'another user may not');
    # is_deeply() takes 150 and '150' for the same, but a client may not
    my $json = JSON->new->canonical;
    my $text = $json->encode(call('root@pam', 'status')->{containers});
    like($text, qr/"ctid":150,.*"uid":300000,.*"ctid":151,/, 'numbers in the JSON of status');

    my $warned = '';
    local $SIG{__WARN__} = sub { $warned .= $_[0] };
    is_deeply(call('node@pve', 'vms'), [], 'no VM.Audit: no VM');
    is_deeply(call('node@pve', 'vms', all => 1), [], 'nor with all');
    is($warned, '', "and the hidden VMs' configurations aren't read");
    my $vms = call('some@pve', 'vms', all => 1);
    is_deeply([map { $_->{vmid} } @$vms], [101], 'VM.Audit on one');
    like(texts($vms->[0]), qr/container 150 /, 'the container the user may see is named');
    unlike(texts($vms->[0]), qr/151|400000/, 'the other one is not');
    is_deeply([map { $_->{vmid} } call('root@pam', 'vms')->@*], [101, 102], 'D-Bus VMs only');
    $text = $json->encode(call('root@pam', 'vms')->[1]);
    like($text, qr/"uids":\[500000\],"vmid":102\}/, 'and in the JSON of vms');
    is_deeply(
        [map { $_->{vmid} } call('root@pam', 'vms', all => 1)->@*],
        [101, 102, 103],
        'all, without the template and the vanished VM',
    );
    like($warned, qr/VM 105: no configuration/, 'which is logged');
    eval { call('root@pam', 'vms', all => 'bogus') };
    like($@, qr/all|verification failed/, 'a bad value for all is refused');

    no warnings 'redefine';
    local *PVE::WshStreaming::have_dbus_display = sub { return 0 };
    $status = call('root@pam', 'status');
    is($status->{supported}, 0, 'a qemu-server without the D-Bus display: not supported');
    is($status->{checks}->[0]->{ok}, 0, 'the check says so');
    is_deeply(call('root@pam', 'vms', all => 1), [], 'and no VMs');
};

subtest 'managing Wolf in a container: root@pam only' => sub {
    local %ct_raw = (
        150 => "hostname: wolf\nunprivileged: 1\n$mount$idmap",
        152 => "hostname: plain\nunprivileged: 1\n$idmap",
    );
    local %vm_raw = (
        101 => $dbus,
        102 => "name: later\nvga: std\n[PENDING]\nvga: std,display=dbus\n",
        103 => "name: plain\nvga: std\n",
        104 => "${dbus}template: 1\n",
    );
    local %running = (150 => 1, 152 => 1);

    # the container's wsh-wolf and the task, stood in for
    my (@runs, $rc, $out, $err, $log);
    no warnings 'redefine';
    local *PVE::WshStreaming::run_wsh_wolf = sub {
        my ($ctid, $args, %param) = @_;
        push @runs, [$ctid, @$args];
        $param{outfunc}->($_) for split(/\n/, $out);
        $param{errfunc}->($_) for split(/\n/, $err);
        return $rc;
    };
    local *PVE::RPCEnvironment::fork_worker = sub {
        my ($self, $type, $id, $user, $code) = @_;
        $log = '';
        open(my $fh, '>', \$log) or die "$!\n";
        my $stdout = select($fh);
        eval { $code->() };
        print "TASK ERROR: $@" if $@;
        select($stdout);
        close($fh);
        return "UPID:pve:$type:$id:$user:";
    };
    my $reset = sub {
        @runs = ();
        ($rc, $out, $err, $log) = (0, '', '', undef);
    };
    $reset->();

    my %calls = (
        wolf_status => ['GET', 'containers/150/wolf', {}],
        wolf_control => ['POST', 'containers/150/wolf', { action => 'restart' }],
        add_vm => ['POST', 'containers/150/vms', { vmid => 101 }],
        remove_vm => ['DELETE', 'containers/150/vms/101', {}],
    );
    for my $name (sort keys %calls) {
        my ($method, $path, $param) = $calls{$name}->@*;
        my ($handler, $info) = PVE::API2::WshStreaming->find_handler($method, $path, {});
        is($info && $info->{name}, $name, "$method $path: $name");
        is($info->{proxyto}, 'node', "$name: answered by the node");
        ok($info->{protected}, "$name: run by pvedaemon");
        my %param = (ctid => 150, ($name eq 'remove_vm' ? (vmid => 101) : ()), %$param);
        for my $user ('node@pve', 'admin@pve', 'guests@pve') {
            eval { call($user, $name, %param) };
            my $e = $@;
            like($e, qr/only root\@pam may manage Wolf/, "$name: refused to $user");
            is(ref($e) && $e->{code}, 403, "$name: 403 for $user");
        }
    }
    is_deeply(\@runs, [], 'nothing was run for them');

    for my $ctid (999, 152) {
        eval { call('root@pam', 'wolf_control', ctid => $ctid, action => 'start') };
        like($@, qr/ctid: CT $ctid is not a streaming container on this node/, "CT $ctid refused");
    }
    $running{150} = 0;
    eval { call('root@pam', 'add_vm', ctid => 150, vmid => 101) };
    like($@, qr/ctid: CT 150 is not running/, 'a stopped container refused');
    $running{150} = 1;
    eval { call('root@pam', 'wolf_control', ctid => 150, action => 'reload') };
    like($@, qr/action/, 'an unknown action refused');
    my %bad_vm = (
        199 => qr/VM 199 doesn't exist on this node/,
        103 => qr/VM 103 has no D-Bus display/,
        104 => qr/VM 104 is a template/,
    );
    for my $vmid (sort keys %bad_vm) {
        eval { call('root@pam', 'add_vm', ctid => 150, vmid => $vmid) };
        like($@, qr/vmid: $bad_vm{$vmid}/, "VM $vmid refused");
    }
    is_deeply(\@runs, [], 'and nothing was run');

    my @names = ('101=win98', '102=later');
    is_deeply(PVE::WshStreaming::vm_names(), \@names,
        "the names: D-Bus VMs (also pending) with a name, no template");
    for my $action (qw(start stop restart)) {
        $reset->();
        $out = "wsh-wolf.service: active, enabled";
        my $upid = call('root@pam', 'wolf_control', ctid => 150, action => $action);
        is($upid, "UPID:pve:wshwolf$action:150:root\@pam:", "$action: a task");
        my @first = $action eq 'stop' ? () : ([150, 'names', @names]);
        is_deeply(\@runs, [@first, [150, $action]], "$action: wsh-wolf $action, names first");
        like($log, qr/^pct exec 150 -- wsh-wolf $action\nwsh-wolf.service: active/m, "$action: logged");
        like($log, qr/^pct exec 150 -- wsh-wolf names 101=win98 102=later\n/, "$action: names logged")
            if @first;
    }
    {
        # a wsh-wolf without 'names' in the container: only a line in the log
        $reset->();
        local *PVE::WshStreaming::run_wsh_wolf = sub {
            my ($ctid, $args) = @_;
            push @runs, [$ctid, @$args];
            return $args->[0] eq 'names' ? 2 : 0;
        };
        call('root@pam', 'wolf_control', ctid => 150, action => 'restart');
        is_deeply([map { $_->[1] } @runs], ['names', 'restart'], 'an old wsh-wolf: restarted anyway');
        like($log, qr/names weren't passed to Wolf \(exit code 2\)/, 'and said so');
        unlike($log, qr/TASK ERROR/, 'the task succeeds');
    }
    {
        local %vm_raw = (101 => "vga: std,display=dbus\n", 103 => "name: plain\nvga: std\n",
            106 => "name: vm106\nvga: std,display=dbus\n");
        is_deeply(PVE::WshStreaming::vm_names(), [], 'no name, no D-Bus display, vm<id>: none');
        $reset->();
        call('root@pam', 'wolf_control', ctid => 150, action => 'start');
        is_deeply(\@runs, [[150, 'start']], 'no names: wsh-wolf names not run');
    }
    is_deeply(
        PVE::WshStreaming::wsh_wolf_command(150, 'restart'),
        ['pct', 'exec', 150, '--', 'wsh-wolf', 'restart'],
        'through pct exec',
    );

    $reset->();
    call('root@pam', 'add_vm', ctid => 150, vmid => 101);
    is_deeply(\@runs, [[150, 'names', @names], [150, 'add-vm', 101, '--restart']], 'add-vm');
    $reset->();
    call('root@pam', 'add_vm', ctid => 150, vmid => 102);
    is_deeply(
        \@runs,
        [[150, 'names', @names], [150, 'add-vm', 102, '--restart']],
        'a VM with the D-Bus display pending',
    );
    $reset->();
    $rc = 1;
    $err = "wsh-wolf: VM 101: Its bus refused this container";
    call('root@pam', 'add_vm', ctid => 150, vmid => 101);
    like($log, qr/Its bus refused.*\nTASK ERROR: wsh-wolf in CT 150 failed \(exit code 1\)/s,
        'a failure fails the task, with what wsh-wolf said');
    $reset->();
    call('root@pam', 'remove_vm', ctid => 150, vmid => 199);
    is_deeply(\@runs, [[150, 'remove-vm', 199, '--restart']], 'remove-vm, also of a VM that is gone');

    $reset->();
    $out = '{"api-version": 1, "running": true, "vmids": [101], "checks": []}';
    is_deeply(
        call('root@pam', 'wolf_status', ctid => 150),
        { 'api-version' => 1, running => JSON::true, vmids => [101], checks => [] },
        "Wolf's status",
    );
    is_deeply(\@runs, [[150, 'status', '--output-format', 'json']], 'from wsh-wolf status');
    ($rc, $out) = (1, '{"api-version": 1, "error": "no state"}');
    is(call('root@pam', 'wolf_status', ctid => 150)->{error}, 'no state', 'its error');
    ($rc, $out, $err) = (127, '', 'lxc-attach: Failed to exec "wsh-wolf": No such file or directory');
    eval { call('root@pam', 'wolf_status', ctid => 150) };
    like($@, qr/wsh-wolf isn't installed in CT 150 .*Failed to exec/, 'without wsh-wolf');
    ($rc, $out, $err) = (2, "usage: something\n", '');
    eval { call('root@pam', 'wolf_status', ctid => 150) };
    like($@, qr/gave no answer \(exit code 2\): usage: something/, 'an answer that is no JSON');
};

subtest "the command's text" => sub {
    my $text = sub {
        my ($name, $data) = @_;
        my $out = '';
        open(my $fh, '>', \$out) or die "$!\n";
        my $stdout = select($fh);
        eval { $PVE::CLI::wsh_streaming::cmddef->{$name}->[4]->($data, undef, {}) };
        my $err = $@;
        select($stdout);
        close($fh);
        die $err if $err;
        return $out;
    };

    local %ct_raw = (150 => "hostname: wolf\nunprivileged: 1\n$mount$idmap");
    my $status = $text->('status', call('root@pam', 'status'));
    like($status, qr/^\[ok\] qemu-server has the D-Bus display/m, 'a passed check');
    like($status, qr/^container 150 \(wolf\): stopped, unprivileged, root is uid 300000$/m, 'CT');
    like(
        $status,
        qr/^  \[!!\] .*subuid doesn't let root .*\n {7}Add to .*root:300000:65536$/m,
        'a failed check',
    );
    like($status, qr/^Wolf configuration: manual setup/m, "Wolf's configuration");
    like(
        $text->('status', { checks => [], containers => [], 'hidden-containers' => 0 }),
        qr/^no streaming container on this node$/m,
        'no container',
    );

    local %vm_raw = (101 => $dbus);
    my $vms = $text->('vms', call('root@pam', 'vms'));
    like(
        $vms,
        qr/^101 \(win98\): stopped, display dbus, audio dbus, dbus-display-uids none$/m,
        'a VM',
    );
    like($vms, qr/^  error: The VM's bus refuses container 150/m, 'and its issue');
    is($text->('vms', []), "no VM to show on this node\n", 'no VM');

    $ct_raw{151} = "unprivileged: 1\n$mount";
    $vms = $text->('vms', call('root@pam', 'vms'));
    like($vms, qr/^  error: The VM's bus refuses 2 streaming containers/m, 'two containers');
    like(
        $vms,
        qr/^    For container 150 [^\n]*:\n    qm set 101 --dbus-display-uids '300000'$/m,
        'a line for each, indented',
    );
    unlike($vms, qr/\?/, 'no line end printed as a ?');
};

is(
    PVE::CLI::wsh_streaming::printable("a\e[31mb\n\x{e9}"),
    'a?[31mb??',
    'the command prints no control characters',
);

done_testing();
