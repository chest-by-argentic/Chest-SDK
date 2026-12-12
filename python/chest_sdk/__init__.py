"""The client a Chest server tool written in Python embeds.

A Chest server tool is an ordinary web server that runs in a container
without network, started by its Chest. This package gives it, server-side
and with the standard library alone:

- ``member``: the member the Chest asserts on a request;
- ``chest``: the Chest itself (its organization, time zone and language,
  where the tool is reached);
- ``database``: the address of the tool's own PostgreSQL database;
- ``members``: who else has the tool;
- ``notifications``: badges and notifications inside the Chest;
- ``events``: its members' lifecycle and the events between tools;
- ``schedules``: the runs of its schedules;
- ``actions``: what Perseus does in it in a member's name;
- ``errors``: what the calls raise;
- ``testing``: a fake Chest for the tool's own tests.

Every module is imported by its name (``from chest_sdk import members``).
The calls block: a tool on an event loop runs them in a thread
(``asyncio.to_thread``).
"""
