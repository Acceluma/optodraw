# Sources of the model dimensions

Every number in a model script names a row here with `# src: <key>`. A row marked `estimated` has no source
yet; it is listed for review and replaced when its source is read.

| key | part | dimension | value (mm) | source | read | status |
|---|---|---|---|---|---|---|
| grid-metric-pitch | metric table, breadboard | hole pitch | 25.0 | to read: Thorlabs metric table and breadboard pages | | estimated |
| m6-minor | metric table, breadboard | M6 x 1 internal thread, minor diameter D1 | 4.917 | ISO 724 basic dimensions, M6 x 1: D1 = 4.917 mm | 2026-11-23 | sourced |
| table-skin | optical table | top skin thickness | 4.8 | to read: Thorlabs optical table top construction | | estimated |
| hole-chamfer | optical table | chamfer at the mouth of a tapped hole | 0.5 | to read: Thorlabs table hole drawing | | estimated |
