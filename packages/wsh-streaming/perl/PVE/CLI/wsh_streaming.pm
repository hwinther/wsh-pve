package PVE::CLI::wsh_streaming;

# The command wsh-streaming: the API's read-only calls on this node, as text or, with
# --output-format, as JSON or YAML.

use strict;
use warnings;

use PVE::CLIFormatter;
use PVE::CLIHandler;
use PVE::INotify;
use PVE::RESTHandler;
use PVE::RPCEnvironment;

use PVE::API2::WshStreaming;

use base qw(PVE::CLIHandler);

my $nodename = PVE::INotify::nodename();

sub setup_environment {
    PVE::RPCEnvironment->setup_default_cli_env();
}

# Names come from the guests' configurations: no control characters to the terminal
sub printable {
    my ($text) = @_;
    return $text =~ s/[^\x20-\x7e]/?/gr;
}

my sub say_line {
    my ($line) = @_;
    print printable($line) . "\n";
}

my sub print_checks {
    my ($checks, $indent) = @_;
    for my $check (@$checks) {
        say_line($indent . ($check->{ok} ? '[ok] ' : '[!!] ') . $check->{text});
        say_line("$indent     $check->{fix}") if !$check->{ok};
    }
}

my sub print_issues {
    my ($issues, $indent) = @_;
    for my $issue (@$issues) {
        my ($first, @more) = split(/\n/, $issue->{text});
        say_line("$indent$issue->{level}: $first");
        say_line("$indent  $_") for @more;
    }
}

my sub print_status {
    my ($status) = @_;

    print_checks($status->{checks}, '');
    for my $ct ($status->{containers}->@*) {
        my $state = $ct->{running} ? 'running' : 'stopped';
        my $kind = $ct->{unprivileged} ? 'unprivileged' : 'privileged';
        my $uid = $ct->{uid} // 'unknown';
        say_line("container $ct->{ctid} ($ct->{hostname}): $state, $kind, root is uid $uid");
        print_checks($ct->{checks}, '  ');
        print_issues($ct->{issues}, '  ');
    }
    say_line('no streaming container on this node') if !$status->{containers}->@*;
    say_line('Wolf configuration: manual setup (not managed by the node)');
}

my sub print_vms {
    my ($vms) = @_;

    for my $vm (@$vms) {
        my $state = $vm->{running} ? 'running' : 'stopped';
        my $display = $vm->{display} . ($vm->{gl} ? ' with GL' : '');
        my $audio = $vm->{audio} // 'none';
        my $uids = join(';', $vm->{uids}->@*) || 'none';
        say_line("$vm->{vmid} ($vm->{name}): $state, display $display, audio $audio,"
            . " dbus-display-uids $uids");
        print_issues($vm->{issues}, '  ');
    }
    say_line('no VM to show on this node') if !@$vms;
}

my sub printer {
    my ($print_text) = @_;
    return sub {
        my ($data, $schema, $options) = @_;
        if (($options->{'output-format'} // 'text') eq 'text') {
            $print_text->($data);
        } else {
            PVE::CLIFormatter::print_api_result($data, $schema, undef, $options);
        }
    };
}

our $cmddef = {
    status => [
        'PVE::API2::WshStreaming',
        'status',
        [],
        { node => $nodename },
        printer(\&print_status),
        $PVE::RESTHandler::standard_output_options,
    ],
    vms => [
        'PVE::API2::WshStreaming',
        'vms',
        [],
        { node => $nodename },
        printer(\&print_vms),
        $PVE::RESTHandler::standard_output_options,
    ],
};

1;
