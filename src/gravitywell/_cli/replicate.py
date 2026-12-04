"""`gravitywell replicate`, which copies the saved primary to the secondary."""

import click
from httpx2 import HTTPStatusError, RequestError

from gravitywell import replicate
from gravitywell._cli.shared import load_saved, pi_hole, reason
from gravitywell.config import load_pi_holes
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
def replicate_command(update_gravity: bool) -> None:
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
    pi_holes = load_saved(load_pi_holes)
    if pi_holes.secondary is None:
        raise click.ClickException("No secondary Pi-hole is saved: add one with `gravitywell setup`.")
    primary, secondary = pi_holes.primary, pi_holes.secondary
    click.echo(f"Replicating {primary.url} onto {secondary.url}...")
    try:
        with pi_hole(primary) as primary_api, pi_hole(secondary) as secondary_api:
            report = replicate(primary_api, secondary_api, update_gravity=update_gravity)
    except HTTPStatusError as error:
        url = error.request.url.copy_with(path="/", query=None)
        message = f"{url} answered {error.response.status_code} ({reason(error.response)})."
        if error.response.status_code == 403:
            message += " With application passwords, both Pi-holes need webserver.api.app_sudo on."
        raise click.ClickException(message) from error
    except RequestError as error:
        url = error.request.url.copy_with(path="/", query=None)
        raise click.ClickException(f"Couldn't reach {url}: {str(error) or type(error).__name__}.") from error
    except TimeoutError as error:
        raise click.ClickException(str(error)) from error
    _show(report)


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
