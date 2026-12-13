"""`gravitywell replicate`, which copies the saved primary to the secondary."""

import click

from gravitywell import replicate
from gravitywell._cli.errors import site
from gravitywell._cli.pi_holes import PiHoles, pass_pi_holes
from gravitywell.models import ReplicationReport

# How FTL names a gravity table it restored, before the table's name.
_TABLE_PREFIX = "etc/pihole/gravity.db->"


@click.command(name="replicate")
@click.option(
    "--no-gravity",
    "update_gravity",
    flag_value=False,
    default=True,
    help="Leave the secondary's gravity as it is: a list it didn't have blocks nothing there until its next update.",
)
@pass_pi_holes
def replicate_command(pi_holes: PiHoles, update_gravity: bool) -> None:
    """Copy the saved primary's rules, lists and settings to the secondary.

    It copies the primary's groups, lists, domain rules and clients, and its
    DNS, resolver and database settings, such as local DNS records and
    upstreams, as they are now, then updates the secondary's gravity. It copies
    once: run it again after changing the primary, such as from cron. The
    secondary keeps its passwords, web server, DHCP and NTP settings, the
    settings of its own machine, and those an environment variable sets. It
    never changes the primary. With application passwords, both Pi-holes need
    webserver.api.app_sudo on.
    """
    primary, secondary = pi_holes.pair()
    click.echo(f"Replicating {site(primary.base_url)} onto {site(secondary.base_url)}...")
    _show(report=replicate(primary, secondary, update_gravity=update_gravity))


def _show(report: ReplicationReport) -> None:
    tables = ", ".join(table.removeprefix(_TABLE_PREFIX) for table in report.tables)
    click.echo(f"Restored the gravity tables: {tables}.")
    if report.changed:
        click.echo(f"Changed {_count(report.changed, 'setting')}: {', '.join(report.changed)}.")
    else:
        click.echo("Changed no settings: they were the same.")
    if report.skipped:
        click.echo(
            f"Left {_count(report.skipped, 'setting')} that an environment variable sets on the secondary, or that it "
            f"doesn't have: {', '.join(report.skipped)}."
        )
    if report.gravity is None:
        return
    if not report.gravity.succeeded:
        click.echo(report.gravity.output, err=True)
        raise click.ClickException("The secondary's gravity update failed: its output is above.")
    click.echo("Updated the secondary's gravity.")


def _count(items: list[str], noun: str) -> str:
    return f"1 {noun}" if len(items) == 1 else f"{len(items)} {noun}s"
