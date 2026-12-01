package PVE::API2::WshStreaming;

# /nodes/{node}/wsh-streaming, the API of the node's "Streaming" panel: read only. pve-manager's
# PVE::API2::Nodes mounts it when this package is installed. What it reads: PVE::WshStreaming.

use strict;
use warnings;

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

1;
