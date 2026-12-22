package PVE::API2::WshStreaming;

# /nodes/{node}/wsh-streaming, the API of the node's "Streaming" panel. pve-manager's
# PVE::API2::Nodes mounts it when this package is installed. What it reads: PVE::WshStreaming. The
# calls under containers/{ctid} look into a streaming container and change its Wolf through the
# container's wsh-wolf command (the wsh-wolf package): only root@pam may use them for now.

use strict;
use warnings;

use JSON;

use PVE::Exception qw(raise_param_exc raise_perm_exc);
use PVE::JSONSchema qw(get_standard_option);
use PVE::RESTHandler;
use PVE::RPCEnvironment;

use PVE::WshStreaming;

use base qw(PVE::RESTHandler);

my $check_schema = {
    type => 'array',
    items => {
        type => 'object',
        properties => {
            id => { type => 'string', description => "The check's name." },
            ok => { type => 'boolean', description => "Whether it passed." },
            text => {
                type => 'string',
                description => "What is there when it passed, else what is missing.",
            },
            fix => { type => 'string', description => "What to do when it failed." },
        },
    },
};

my $issue_schema = {
    type => 'array',
    items => {
        type => 'object',
        properties => {
            level => {
                type => 'string',
                enum => ['info', 'warning', 'error'],
                description => "How serious it is.",
            },
            text => {
                type => 'string',
                description => "What is wrong, and how to fix it. It may have several lines.",
            },
        },
    },
};

# Who may look into a streaming container and change its Wolf (add and remove VMs, start, stop and
# restart it): only root@pam for now, not a privilege, so that no role grants it by accident. The
# one place to change when it becomes a privilege.
sub may_manage_wolf {
    my ($user) = @_;
    return defined($user) && $user eq 'root@pam' ? 1 : 0;
}

my sub assert_may_manage_wolf {
    my $user = PVE::RPCEnvironment::get()->get_user();
    raise_perm_exc("only root\@pam may manage Wolf in a streaming container")
        if !may_manage_wolf($user);
}

my $manage_permissions = {
    description => "Only root\@pam, for now.",
    user => 'all',
};

# The streaming container {ctid} that runs, else a parameter error
my sub running_container {
    my ($ctid) = @_;
    my $ct = eval { PVE::WshStreaming::streaming_container($ctid) };
    raise_param_exc({ ctid => $@ =~ s/\n$//r }) if $@;
    return $ct;
}

# A task (UPID) that runs the container's wsh-wolf with @$args, its output in the task's log
my sub wsh_wolf_task {
    my ($ctid, $type, $args, $with_names) = @_;

    my $rpcenv = PVE::RPCEnvironment::get();
    my $worker = sub {
        # The VMs' names first, so that the apps of VMs that are stopped when Wolf starts get
        # theirs: the container can't read the configurations. Not needed for the action: a
        # wsh-wolf without 'names' (an older package in the container) only gets a line in the
        # task's log.
        my $names = $with_names ? PVE::WshStreaming::vm_names() : [];
        if (@$names) {
            print "pct exec $ctid -- wsh-wolf names " . join(' ', @$names) . "\n";
            my $rc = PVE::WshStreaming::run_wsh_wolf(
                $ctid, ['names', @$names],
                outfunc => sub { print "$_[0]\n" },
                errfunc => sub { print "$_[0]\n" },
                timeout => 60,
            );
            print "the VMs' names weren't passed to Wolf (exit code $rc): the apps of VMs that"
                . " are stopped when Wolf starts may show only their ID\n"
                if $rc;
        }
        print "pct exec $ctid -- wsh-wolf " . join(' ', @$args) . "\n";
        my $rc = PVE::WshStreaming::run_wsh_wolf(
            $ctid, $args,
            outfunc => sub { print "$_[0]\n" },
            errfunc => sub { print "$_[0]\n" },
            timeout => 180,
        );
        die "wsh-wolf in CT $ctid failed (exit code $rc)\n" if $rc;
    };
    return $rpcenv->fork_worker($type, $ctid, $rpcenv->get_user(), $worker);
}

my $ctid_param = get_standard_option('pve-vmid', { description => "The streaming container's ID." });

# The streaming containers, with 'visible' set on those the user may see
my sub containers {
    my $rpcenv = PVE::RPCEnvironment::get();
    my $authuser = $rpcenv->get_user();

    my $cts = PVE::WshStreaming::containers();
    for my $ct (@$cts) {
        # a copy: JSON gives a number that was used as text as a string
        my $ctid = $ct->{ctid};
        $ct->{visible} = $rpcenv->check($authuser, "/vms/$ctid", ['VM.Audit'], 1) ? 1 : 0;
    }
    return $cts;
}

__PACKAGE__->register_method({
    name => 'index',
    path => '',
    method => 'GET',
    proxyto => 'node',
    permissions => {
        check => ['perm', '/nodes/{node}', ['Sys.Audit']],
    },
    description => "Streaming index.",
    parameters => {
        additionalProperties => 0,
        properties => {
            node => get_standard_option('pve-node'),
        },
    },
    returns => {
        type => 'array',
        items => {
            type => "object",
            properties => {
                name => { type => 'string' },
            },
        },
        links => [{ rel => 'child', href => "{name}" }],
    },
    code => sub {
        my ($param) = @_;

        return [
            { name => 'status' }, { name => 'vms' },
        ];
    },
});

__PACKAGE__->register_method({
    name => 'status',
    path => 'status',
    method => 'GET',
    proxyto => 'node',
    permissions => {
        check => ['perm', '/nodes/{node}', ['Sys.Audit']],
        description => "Only containers the user has 'VM.Audit' on ('/vms/<ctid>') are listed;"
            . " 'hidden-containers' counts the others.",
    },
    description => "Whether the node can stream VMs with Wolf, what is missing, and its"
        . " streaming containers: those with the directory of the VMs' D-Bus display buses.",
    parameters => {
        additionalProperties => 0,
        properties => {
            node => get_standard_option('pve-node'),
        },
    },
    returns => {
        type => 'object',
        properties => {
            'api-version' => {
                type => 'integer',
                description => "The version of this API.",
            },
            supported => {
                type => 'boolean',
                description => "Whether the installed qemu-server has what streaming needs.",
            },
            'wolf-config' => {
                type => 'string',
                enum => ['manual'],
                description => "Who manages Wolf's configuration. 'manual': it is set up by hand"
                    . " in the container, and the node doesn't know it.",
            },
            checks => { %$check_schema, description => "What the node needs." },
            containers => {
                type => 'array',
                description => "The streaming containers the user may see.",
                items => {
                    type => 'object',
                    properties => {
                        ctid => get_standard_option('pve-vmid'),
                        hostname => { type => 'string', description => "Its host name." },
                        running => { type => 'boolean', description => "Whether it runs." },
                        unprivileged => {
                            type => 'boolean',
                            description => "Whether it is an unprivileged container.",
                        },
                        uid => {
                            type => 'integer',
                            optional => 1,
                            description => "The uid its root has on the node, if known.",
                        },
                        mount => {
                            type => 'string',
                            description => "The option that mounts the buses' directory.",
                        },
                        checks => {
                            %$check_schema,
                            description => "What the container needs on the node.",
                        },
                        issues => { %$issue_schema, description => "Errors and warnings." },
                    },
                },
            },
            'hidden-containers' => {
                type => 'integer',
                minimum => 0,
                description => "How many streaming containers the user may not see.",
            },
            'can-manage' => {
                type => 'boolean',
                description => "Whether the user may look into the streaming containers and"
                    . " change their Wolf (the calls under containers/{ctid}).",
            },
        },
    },
    code => sub {
        my ($param) = @_;

        my $cts = containers();
        my @visible = grep { delete $_->{visible} } @$cts;

        return {
            'api-version' => PVE::WshStreaming::API_VERSION,
            supported => PVE::WshStreaming::have_dbus_display(),
            'wolf-config' => 'manual',
            checks => PVE::WshStreaming::node_checks(),
            containers => \@visible,
            'hidden-containers' => scalar(@$cts) - scalar(@visible),
            'can-manage' => may_manage_wolf(PVE::RPCEnvironment::get()->get_user()),
        };
    },
});

__PACKAGE__->register_method({
    name => 'vms',
    path => 'vms',
    method => 'GET',
    proxyto => 'node',
    protected => 1, # only root may read the VMs' pid files and the buses' directory
    permissions => {
        check => ['perm', '/nodes/{node}', ['Sys.Audit']],
        description => "Only VMs the user has 'VM.Audit' on ('/vms/<vmid>') are listed. A"
            . " container's ID and uid are only named with 'VM.Audit' on the container.",
    },
    description => "This node's VMs with the D-Bus display, and what keeps them from being"
        . " streamed. Templates are left out.",
    parameters => {
        additionalProperties => 0,
        properties => {
            node => get_standard_option('pve-node'),
            all => {
                type => 'boolean',
                optional => 1,
                default => 0,
                description => "Also list the VMs without the D-Bus display.",
            },
        },
    },
    returns => {
        type => 'array',
        items => {
            type => 'object',
            properties => {
                vmid => get_standard_option('pve-vmid'),
                name => { type => 'string', description => "The VM's name." },
                running => { type => 'boolean', description => "Whether it runs." },
                display => {
                    type => 'string',
                    enum => ['dbus', 'vnc'],
                    description => "'dbus' (the D-Bus display, next to VNC) or 'vnc' (none).",
                },
                gl => {
                    type => 'boolean',
                    description => "Whether the D-Bus display is the one with GL.",
                },
                audio => {
                    type => 'string',
                    optional => 1,
                    description => "The driver of audio0, if the VM has one.",
                },
                uids => {
                    type => 'array',
                    description => "The uids in dbus-display-uids.",
                    items => { type => 'integer' },
                },
                'uid-ok' => {
                    type => 'boolean',
                    optional => 1,
                    description => "Whether the VM's bus lets a streaming container in, or will"
                        . " when the VM starts. Missing without the D-Bus display, and without"
                        . " a container whose uid is known.",
                },
                socket => {
                    type => 'boolean',
                    description => "Whether the VM's bus is there (only while the VM runs).",
                },
                issues => { %$issue_schema, description => "Errors, warnings and notes." },
            },
        },
    },
    code => sub {
        my ($param) = @_;

        my $rpcenv = PVE::RPCEnvironment::get();
        my $authuser = $rpcenv->get_user();
        my $may_see = sub {
            my ($vmid) = @_;
            return $rpcenv->check($authuser, "/vms/$vmid", ['VM.Audit'], 1);
        };

        return PVE::WshStreaming::vm_rows(containers(), $may_see, $param->{all});
    },
});

__PACKAGE__->register_method({
    name => 'wolf_status',
    path => 'containers/{ctid}/wolf',
    method => 'GET',
    proxyto => 'node',
    protected => 1,
    permissions => $manage_permissions,
    description => "The state of Wolf in a running streaming container: what its 'wsh-wolf status"
        . " --output-format json' says (the wsh-wolf package; its JSON, api-version 1, is"
        . " described in the wsh-pve display reference). A failure of wsh-wolf is an object with"
        . " 'error'.",
    parameters => {
        additionalProperties => 0,
        properties => {
            node => get_standard_option('pve-node'),
            ctid => $ctid_param,
        },
    },
    returns => {
        type => 'object',
        additionalProperties => 1,
        properties => {
            'api-version' => { type => 'integer', description => "wsh-wolf's API version." },
            error => { type => 'string', optional => 1, description => "Why wsh-wolf failed." },
        },
    },
    code => sub {
        my ($param) = @_;

        assert_may_manage_wolf();
        my $ctid = $param->{ctid};
        running_container($ctid);

        my ($out, $err) = ('', '');
        my $rc = PVE::WshStreaming::run_wsh_wolf(
            $ctid,
            ['status', '--output-format', 'json'],
            outfunc => sub { $out .= "$_[0]\n" },
            errfunc => sub { $err .= "$_[0]\n" },
            timeout => 30,
        );
        my $res = eval { decode_json($out) };
        return $res if ref($res) eq 'HASH' && defined($res->{'api-version'});

        my $said = $err =~ s/\s+$//r || $out =~ s/\s+$//r || 'nothing';
        die "wsh-wolf isn't installed in CT $ctid (apt install wsh-wolf in the container): $said\n"
            if $rc == 127 || $said =~ /No such file or directory|Failed to exec/;
        die "wsh-wolf in CT $ctid gave no answer (exit code $rc): $said\n";
    },
});

__PACKAGE__->register_method({
    name => 'wolf_control',
    path => 'containers/{ctid}/wolf',
    method => 'POST',
    proxyto => 'node',
    protected => 1,
    permissions => $manage_permissions,
    description => "Start, stop or restart Wolf in a running streaming container (its wsh-wolf"
        . " start, stop or restart). A start or a restart first passes the names of the node's"
        . " VMs with the D-Bus display (wsh-wolf names), so that the apps of stopped VMs get"
        . " theirs. A restart or a stop ends open streams.",
    parameters => {
        additionalProperties => 0,
        properties => {
            node => get_standard_option('pve-node'),
            ctid => $ctid_param,
            action => {
                type => 'string',
                enum => ['start', 'stop', 'restart'],
                description => "What to do.",
            },
        },
    },
    returns => { type => 'string', description => "The task's UPID." },
    code => sub {
        my ($param) = @_;

        assert_may_manage_wolf();
        my ($ctid, $action) = ($param->{ctid}, $param->{action});
        running_container($ctid);
        return wsh_wolf_task($ctid, "wshwolf$action", [$action], $action ne 'stop');
    },
});

__PACKAGE__->register_method({
    name => 'add_vm',
    path => 'containers/{ctid}/vms',
    method => 'POST',
    proxyto => 'node',
    protected => 1,
    permissions => $manage_permissions,
    description => "Let a running streaming container's Wolf stream a VM of this node (its"
        . " wsh-wolf add-vm --restart): the VM's bus is checked from the container, and a bus that"
        . " refuses the container fails the task with the 'qm set' command. Wolf is restarted"
        . " (or started) when the VM is added, which ends open streams. The names of the node's"
        . " VMs with the D-Bus display are passed first (wsh-wolf names), so that the apps of"
        . " stopped VMs get theirs.",
    parameters => {
        additionalProperties => 0,
        properties => {
            node => get_standard_option('pve-node'),
            ctid => $ctid_param,
            vmid => get_standard_option('pve-vmid', { description => "The VM to stream." }),
        },
    },
    returns => { type => 'string', description => "The task's UPID." },
    code => sub {
        my ($param) = @_;

        assert_may_manage_wolf();
        my ($ctid, $vmid) = ($param->{ctid}, $param->{vmid});
        raise_param_exc({ vmid => "the installed qemu-server has no D-Bus display" })
            if !PVE::WshStreaming::have_dbus_display();
        eval { PVE::WshStreaming::assert_streamable_vm($vmid) };
        raise_param_exc({ vmid => $@ =~ s/\n$//r }) if $@;
        running_container($ctid);
        return wsh_wolf_task($ctid, 'wshwolfaddvm', ['add-vm', $vmid, '--restart'], 1);
    },
});

__PACKAGE__->register_method({
    name => 'remove_vm',
    path => 'containers/{ctid}/vms/{vmid}',
    method => 'DELETE',
    proxyto => 'node',
    protected => 1,
    permissions => $manage_permissions,
    description => "Stop streaming a VM from a running streaming container (its wsh-wolf"
        . " remove-vm --restart). The VM needn't exist any more. Wolf is restarted when the VM was"
        . " listed, which ends open streams.",
    parameters => {
        additionalProperties => 0,
        properties => {
            node => get_standard_option('pve-node'),
            ctid => $ctid_param,
            vmid => get_standard_option('pve-vmid', { description => "The VM." }),
        },
    },
    returns => { type => 'string', description => "The task's UPID." },
    code => sub {
        my ($param) = @_;

        assert_may_manage_wolf();
        my ($ctid, $vmid) = ($param->{ctid}, $param->{vmid});
        running_container($ctid);
        return wsh_wolf_task($ctid, 'wshwolfrmvm', ['remove-vm', $vmid, '--restart']);
    },
});

1;
