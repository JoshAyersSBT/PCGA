# PCGA 0.22.15 TV library browsing

Open Movies & TV and select TV Series. Combine a genre with an age rating,
including Unrated, and sort the catalog by title, release year, age rating, or
when a show was added. Cards show the year, official rating, and up to two
genres. PCGA asks Jellyfin to filter and sort the catalog before pagination.
[Jellyfin catalog parameters](https://kotlin-sdk.jellyfin.org/dokka/jellyfin-model/org.jellyfin.sdk.model.api.request/-get-items-request/index.html)
[Jellyfin filter choices](https://typescript-sdk.jellyfin.org/interfaces/generated-client.QueryFiltersLegacy.html)

Series search uses the existing fuzzy ranking within the selected filters.
Clearing the search restores the selected catalog sort. Back to library
restores the filters, loaded results, scroll, and focus.

From PCGA 0.22.14, run the preflight and then install when the appliance is
reachable.

```sh
sudo bash upgrade_to_v0.22.15.sh --check
sudo bash upgrade_to_v0.22.15.sh
```
