# Removal requests

A request is handled within 7 days (NFR-10). Anyone may ask for a listing to be
removed: the owner, the publisher or the portal.

Requests go to the address in the API documentation (`CUADRA_API_CONTACT`), or
to the repository's issues when none is set.

1. Find the listing's source and `external_id`, from its page in the API or its
   portal address.
2. At home, record it and take it out of the releases already built:

   ```sh
   uv run python -m cuadra.pipeline suppress <source> <external_id> --note "who, when"
   uv run python -m cuadra.pipeline redact
   ```

   `redact` writes a `-rN` build of each month that holds the listing, without
   it. Figures by zone name no listing and stay as they were.
3. Copy the new builds to the server and import
   ([DEPLOY.md](DEPLOY.md#publish-a-release)). The import deletes the builds
   they replace.
4. Check that the listing's address in the API answers 404, and reply.

`data/suppression.csv` keeps the request, so later releases leave the listing
out. Keep it with the backups.

A request about a whole portal or the whole project: take the server's files
and database down first, then discuss.
