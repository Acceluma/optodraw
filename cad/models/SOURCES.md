# Sources of the model dimensions

Every number in a model script names a row here with `# src: <key>`. A row marked `estimated` has no source
yet; it is listed for review and replaced when its source is read.

| key | part | dimension | value (mm) | source | read | status |
|---|---|---|---|---|---|---|
| grid-metric-pitch | metric table, breadboard | hole pitch | 25.0 | to read: Thorlabs metric table and breadboard pages | | estimated |
| m6-minor | metric table, breadboard | M6 x 1 internal thread, basic minor diameter D1 = D - 1.082532 P | 4.917 | ISO 724 basic dimensions, M6 x 1: D1 = 4.917 mm | 2026-11-23 | sourced |
| table-skin | optical table | top skin thickness | 4.8 | to read: Thorlabs optical table top construction | | estimated |
| hole-chamfer | optical table | chamfer at the mouth of a tapped hole | 0.5 | to read: Thorlabs table hole drawing | | estimated |
| grid-imperial-pitch | imperial table, breadboard | hole pitch | 25.4 | to read: Thorlabs imperial table and breadboard pages | | estimated |
| quarter20-minor | imperial table, breadboard | 1/4-20 UNC internal thread, basic minor diameter D1 = D - 1.082532 P | 4.975 | ASME B1.1 basic profile: 0.25 in - 1.082532 x 0.05 in = 0.19587 in | 2026-11-23 | sourced |
