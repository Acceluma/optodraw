# Sources of the model dimensions

Every number in a model script names a row here with `# src: <key>`. A row marked `estimated` has no source
yet; it is listed for review and replaced when its source is read.

| key | part | dimension | value (mm) | source | read | status |
|---|---|---|---|---|---|---|
| grid-metric-pitch | metric table, breadboard | hole pitch | 25.0 | Thorlabs MB3030/M drawing 0738-E0W, https://media.thorlabs.com/globalassets/items/m/mb/mb3/mb3030_m/0738-E0W.pdf | 2026-11-23 | sourced |
| m6-minor | metric table, breadboard | M6 x 1 internal thread, basic minor diameter D1 = D - 1.082532 P | 4.917 | ISO 724 basic dimensions, M6 x 1: D1 = 4.917 mm | 2026-11-23 | sourced |
| table-skin | optical table | top skin thickness | 4.8 | to read: Thorlabs optical table top construction | | estimated |
| hole-chamfer | optical table | chamfer at the mouth of a tapped hole | 0.5 | to read: Thorlabs table hole drawing | | estimated |
| grid-imperial-pitch | imperial table, breadboard | hole pitch | 25.4 | Thorlabs MB12 drawing 0020-E0W, https://media.thorlabs.com/globalassets/items/m/mb/mb1/mb12/0020-E0W.pdf | 2026-11-23 | sourced |
| quarter20-minor | imperial table, breadboard | 1/4-20 UNC internal thread, basic minor diameter D1 = D - 1.082532 P | 4.975 | ASME B1.1 basic profile: 0.25 in - 1.082532 x 0.05 in = 0.19587 in | 2026-11-23 | sourced |
| post-dia | TR-series post | diameter | 12.7 | Thorlabs TR50/M drawing 0331-E0W, https://media.thorlabs.com/globalassets/items/t/tr/tr5/tr50_m/0331-E0W.pdf | 2026-11-23 | sourced |
| post-len-m | TR-series post, metric | length = the number in the part (TR50/M: 50.0 mm) | 50.0 | TR50/M drawing 0331-E0W (as above) | 2026-11-23 | sourced |
| post-len-in | TR-series post, imperial | length = the number in the part (TR2: 50.8 mm) | 50.8 | Thorlabs TR2 drawing 0335-E0W, https://media.thorlabs.com/globalassets/items/t/tr/tr2/tr2/0335-E0W.pdf | 2026-11-23 | sourced |
| post-cross-hole | TR-series post | Ø3.2 mm cross hole, 10.2 mm from the bottom | 10.2 | TR50/M drawing 0331-E0W | 2026-11-23 | sourced |
| ph-height | PH50/M post holder | height | 50.0 | Thorlabs PH50/M drawing 23132-E0W, https://media.thorlabs.com/globalassets/items/p/ph/ph5/ph50_m/23132-E0W.pdf | 2026-11-23 | sourced |
| ph-od | PH50/M post holder | outer diameter | 25.0 | PH50/M drawing 23132-E0W | 2026-11-23 | sourced |
| ph-bore | PH50/M post holder | bore diameter | 12.8 | PH50/M drawing 23132-E0W | 2026-11-23 | sourced |
| ph-bore-depth | PH50/M post holder | bore depth from the top | 43.2 | PH50/M drawing 23132-E0W | 2026-11-23 | sourced |
| ph-screw-at | PH50/M post holder | thumbscrew axis below the top | 12.7 | PH50/M drawing 23132-E0W | 2026-11-23 | sourced |
| ph-screw | PH50/M post holder | thumbscrew diameter, reach from the body | 14.5, 10.0 | PH50/M drawing 23132-E0W | 2026-11-23 | sourced |
| ph-series-m | PH20/M, PH30/M, PH40/M, PH50/M, PH75/M, PH100/M post holders | height; bore depth from the top; thumbscrew axis below the top (20: 20.0, 14.0, 8.1; 30: 30.0, 23.9, 8.1; 40: 40.0, 33.9, 8.1; 50: 50.0, 43.2, 12.7; 75: 75.0, 68.2, 12.7; 100: 100.0, 93.1, 12.7) | see dimension | Thorlabs drawings 24714-E0W (PH20/M, axis 11.9 above the base), 23130-E0W (PH30/M, 21.9), 23131-E0W (PH40/M, 31.9), 23132-E0W (PH50/M), 23133-E0W (PH75/M), 23134-E0W (PH100/M), https://media.thorlabs.com/globalassets/items/p/ph/ | 2026-11-24 | sourced |
| ph-series-in | PH1, PH1.5, PH2, PH3, PH4 post holders (1/4-20) | height; bore depth; thumbscrew axis below the top (1: 25.4, 19.4, 8.1; 1.5: 38.1, 32.0, 8.1; 2: 50.8, 43.2, 12.7; 3: 76.2, 69.3, 12.7; 4: 101.6, 94.7, 12.7) | see dimension | PH4 drawing 0497-E0W (101.6, 94.7, axis 88.9 above the base); heights from the part names; the PH1, PH1.5, PH2 and PH3 drawings returned 404, so their bore depths and axes follow the metric holder of that size | 2026-11-24 | estimated |
| ph-insert-min | PH post holder | least post insertion: past the thumbscrew axis by 3 mm | 3.0 | the margin past the axis is estimated | 2026-11-23 | estimated |
| ba1s | BA1S/M base | length, width, thickness | 58.4, 25.0, 10.0 | Thorlabs BA1S/M drawing 19226-E0W, https://media.thorlabs.com/globalassets/items/b/ba/ba1/ba1s_m/19226-E0W.pdf | 2026-11-23 | sourced |
| ba1s-holes | BA1S/M base | slot end, round hole centre from the slotted end; centreline | 27.9, 45.7; 12.5 | BA1S/M drawing 19226-E0W | 2026-11-23 | sourced |
| km100-outline | KM100 mount | front outline (square, with the adjuster lobes) | 49.9 | Thorlabs KM100 drawing 6628-E0W, https://media.thorlabs.com/globalassets/items/k/km/km1/km100/6628-E0W.pdf | 2026-11-23 | sourced |
| km100-centre | KM100 mount | optic centre from the bottom and from the side | 25.4 | KM100 drawing 6628-E0W | 2026-11-23 | sourced |
| km100-depth | KM100 mount | plate stack (nominal); depth with knobs; knob reach | 21.1; 38.4; 10.2 | KM100 drawing 6628-E0W | 2026-11-23 | sourced |
| km100-bore | KM100 mount | optic bore diameter, depth; clear aperture | 25.4, 7.0; 24.0 | KM100 drawing 6628-E0W | 2026-11-23 | sourced |
| km100-adjusters | KM100 mount | the body square: the plate edge to the far adjuster's axis (back view 1.75 in); the adjuster axis in from the edges | 44.5; 7.4 | KM100 drawing 6628-E0W | 2026-11-25 | sourced |
| km100-post-hole | KM100 mount | M4 clearance hole under the optic centre, behind the front face | 16.0 | KM100 drawing 6628-E0W | 2026-11-23 | sourced |
| lmr1-body | LMR1 lens mount | outer diameter; height over the flat base; optic centre over the base; thickness | 30.5; 37.3; 22.1; 10.2 | Thorlabs LMR1 drawing 0001-E0W, https://media.thorlabs.com/globalassets/items/l/lm/lmr/lmr1/0001-E0W.pdf | 2026-11-23 | sourced |
| lmr1-bore | LMR1 lens mount | thread bore; clear aperture; lip | 23.7; 22.9; 1.0 | LMR1 drawing 0001-E0W | 2026-11-23 | sourced |
| lmr1-tap | LMR1 lens mount | 8-32 tap in the flat base, in from the face | 5.1 | LMR1 drawing 0001-E0W | 2026-11-23 | sourced |
| lmr1-flat | LMR1 lens mount | width of the flat base | 16.0 | scaled from the LMR1 drawing; not dimensioned | 2026-11-23 | estimated |
| cf125 | CF125 clamping fork | length; prong width; thickness; opening | 73.8; 36.3; 11.2; 26.0 | Thorlabs CF125 drawing CF125-E0W, https://media.thorlabs.com/globalassets/items/c/cf/cf1/cf125/CF125-E0W.pdf | 2026-11-23 | sourced |
| cf125-slot | CF125 clamping fork | the slot's end centres from the rounded far end: 43.2 less 31.5, and 43.2; counterbored for an M6 cap screw | 11.7, 43.2 | CF125 drawing CF125-E0W (1.70 in to the upper centre, 1.24 in between the centres); read again 2026-11-26, it was 31.5 from the wrong end | 2026-11-26 | sourced |
| km05 | KM05 mount | front outline; optic centre from the bottom and the side | 29.5; 14.7 | Thorlabs KM05 drawing 2177-E0W, https://media.thorlabs.com/globalassets/items/k/km/km0/km05/2177-E0W.pdf | 2026-11-23 | sourced |
| km05-bore | KM05 mount | optic bore diameter, depth; clear aperture | 13.0, 5.3; 11.9 | KM05 drawing 2177-E0W | 2026-11-23 | sourced |
| km05-depth | KM05 mount | plate stack; depth with the screws; screw reach | 12.6; 18.9; 7.9 | KM05 drawing 2177-E0W | 2026-11-23 | sourced |
| km05-adjusters | KM05 mount | the body square: the plate edge to the far adjuster's axis (back view 0.97 in); the adjuster axis in from the edges | 24.6; 4.8 | KM05 drawing 2177-E0W | 2026-11-25 | sourced |
| km200 | KM200 mount | front outline; optic centre from the bottom and the side | 76.5; 39.6 | Thorlabs KM200 drawing 6635-E0W, https://media.thorlabs.com/globalassets/items/k/km/km2/km200/6635-E0W.pdf | 2026-11-23 | sourced |
| km200-bore | KM200 mount | optic diameter; clear aperture | 51.1; 49.3 | KM200 drawing 6635-E0W | 2026-11-23 | sourced |
| km200-depth | KM200 mount | plate stack (nominal); depth with knobs; knob reach | 23.8; 40.2; 10.2 | KM200 drawing 6635-E0W | 2026-11-23 | sourced |
| km200-bore-depth | KM200 mount | optic bore depth | 10.0 | read as the 0.40 in front dimension of the KM200 side view; not labelled as the bore | 2026-11-23 | estimated |
| km200-adjusters | KM200 mount | adjuster centre in from the edges (as KM100, same 1/4-80 knobs) | 7.4 | not dimensioned on the KM200 drawing | 2026-11-23 | estimated |
| lmr05 | LMR05 lens mount | outer diameter; height over the base; optic centre; thickness; bore; clear aperture; tap in from the face | 17.8; 24.9; 16.0; 7.6; 11.4; 11.0; 3.8 | Thorlabs LMR05 drawing 2606-E0W, https://media.thorlabs.com/globalassets/items/l/lm/lmr/lmr05/2606-E0W.pdf | 2026-11-23 | sourced |
| lmr2 | LMR2 lens mount | outer diameter; optic centre over the base; thickness; lip bore; clear aperture; tap in from the face | 55.9; 34.4; 12.7; 48.3; 51.7; 5.6 | Thorlabs LMR2 drawing 0003-E0W, https://media.thorlabs.com/globalassets/items/l/lm/lmr/lmr2/0003-E0W.pdf | 2026-11-23 | sourced |
| sm1l10 | SM1L10 lens tube | outer diameter; internal depth; external thread length; length overall; clear aperture | 30.5; 25.4; 3.0; 29.2; 22.9 | Thorlabs SM1L10 drawing 0371-E0W, https://media.thorlabs.com/globalassets/items/s/sm/sm1/sm1l10/0371-E0W.pdf | 2026-11-23 | sourced |
| sm1-thread | SM1 thread | major diameter 1.035 in | 26.29 | SM1L10 drawing 0371-E0W (SM1 = 1.035-40) | 2026-11-23 | sourced |
| sm1d12d | SM1D12D iris | ring diameter; body thickness; thread length; aperture max, min | 35.8; 11.9; 3.3; 12.0, 0.8 | Thorlabs SM1D12D drawing 12155-E0W, https://media.thorlabs.com/globalassets/items/s/sm/sm1/sm1d12d/12155-E0W.pdf | 2026-11-23 | sourced |
| post-lengths | TR-series posts | catalogue lengths: metric 20, 30, 40, 50, 75, 100, 150 mm; imperial 0.5, 0.75, 1, 1.5, 2, 3, 4, 6 in | | the part numbers TR20/M..TR150/M, TR05..TR6 (length in the name; TR50/M and TR2 drawings confirm) | 2026-11-23 | sourced |
| ph2 | PH2 post holder (imperial) | modelled as PH50/M at 2.0 in (50.8 mm), 1/4-20 | 50.8 | the PH2 drawing returned 404 | 2026-11-23 | estimated |
| breadboard | MB3030/M breadboard | size; thickness; first hole from the edge (half a pitch); M6 x 1.0 | 300 x 300; 12.7; 12.5 | MB3030/M drawing 0738-E0W | 2026-11-23 | sourced |
| breadboard-in | MB12 breadboard | size; thickness; first hole from the edge (half a pitch); 1/4-20 | 304.8 x 304.8; 12.7; 12.7 | MB12 drawing 0020-E0W | 2026-11-23 | sourced |
| ba1s-in | BA1S base (imperial) | length, width, thickness; slot end, hole centre from the slotted end; centreline | 58.4, 25.4, 9.5; 27.9, 45.7; 12.7 | Thorlabs BA1S drawing 0079-E0W, https://media.thorlabs.com/globalassets/items/b/ba/ba1/ba1s/0079-E0W.pdf | 2026-11-23 | sourced |
| post-holes | TR-series post | bottom mounting hole depth (M6 or 1/4-20) | 8.6 | TR50/M 0331-E0W and TR2 0335-E0W drawings | 2026-11-23 | sourced |
| m4-minor | M4 x 0.7 thread | basic minor diameter D1 = D - 1.082532 P | 3.242 | ISO 724 basic dimensions | 2026-11-23 | sourced |
| n8-32-minor | 8-32 UNC thread | basic minor diameter D1 = D - 1.082532 P | 3.306 | ASME B1.1 basic profile: 0.164 in - 1.082532 / 32 in = 0.13017 in | 2026-11-23 | sourced |
| m6-clearance | M6 cap screw | medium clearance hole | 6.6 | ISO 273 medium series | 2026-11-23 | sourced |
| quarter20-clearance | 1/4-20 cap screw | medium clearance hole 0.281 in | 7.14 | ASME B18.2.8 medium fit | 2026-11-23 | sourced |
| post-top-depth | TR-series post | depth of the tapped hole at the top | 6.0 | not on the drawing | 2026-11-23 | estimated |
| post-chamfer | TR-series post | chamfer at each end | 0.5 | not dimensioned on the drawing | 2026-11-23 | estimated |
| ph-knob | PH post holder | thumbscrew knob thickness; shaft diameter | 6.0; 5.0 | not dimensioned on the drawing | 2026-11-23 | estimated |
| cf125-shape | CF125 clamping fork | handle width at the rounded far end | 22.0 | scaled from the CF125 drawing | 2026-11-26 | estimated |
| cf125-opening | CF125 clamping fork | the opening's centre from the prong tips (0.15 in) | 3.8 | CF125 drawing CF125-E0W | 2026-11-26 | sourced |
| km-knob | KM-class mounts | adjuster knob diameter; its length is the depth less the plate stack and the screw reach | 9.5 | KM100 drawing 6628-E0W side view, measured off the figure | 2026-11-25 | estimated |
| km-plates | KM-class mounts | the gap between the front and back plates of the KM100 | 1.0 | not dimensioned on the KM100 drawing (a thin line in its side view) | 2026-11-25 | estimated |
| km-post-hole-x | KM05, KM200 mounts | the post hole in the middle of the back plate (KM100: 16.0, in its back plate) | middle | KM05 drawing 2177-E0W bottom view shows the 8-32 hole in the back plate; KM200 not dimensioned | 2026-11-25 | estimated |
| lmr-flat | LMR05, LMR2 lens mounts | width of the flat base | 9.3; 25.0 | scaled from the drawings; not dimensioned | 2026-11-24 | estimated |
| sm1-minor | SM1 thread | basic minor diameter: 26.289 - 1.082532 x 0.635 (1.035-40) | 25.60 | derived from the SM1 thread, 1.035 in - 40 TPI | 2026-11-24 | sourced |
| bore-clearance | KM-class mounts | the optic bore over the optic diameter (a slip fit; equal walls flicker in a render) | 0.2 | not on the drawings | 2026-11-24 | estimated |
| sm05-minor | SM05 thread | basic minor diameter: 13.589 - 1.082532 x 0.635 (0.535-40) | 12.90 | derived from the SM05 thread, 0.535 in - 40 TPI (LMR05 drawing names SM05) | 2026-11-24 | sourced |
| sm2-minor | SM2 thread | basic minor diameter: 51.689 - 1.082532 x 0.635 (2.035-40) | 51.00 | derived from the SM2 thread, 2.035 in - 40 TPI (LMR2 drawing names SM2) | 2026-11-24 | sourced |
| n-bk7-index | lens and mirror glass | refractive index of N-BK7 at 587.6 nm (nd) | 1.5168 | SCHOTT N-BK7 data sheet, nd = 1.51680, https://www.schott.com/shop/advanced-optics/en/Optical-Glass/N-BK7/c/glass-N-BK7 | 2026-11-25 | sourced |
| looks | every model | the PBR values of each look in `_looks.py` (colour, metalness, roughness, transmission); appearance only, no dimension | see `_looks.py` | chosen against photographs of anodized aluminium, stainless steel, brass, protected silver and N-BK7 optics | 2026-11-25 | estimated |
| la-series | N-BK7 plano-convex lenses (LA1540, LA1560, LA1213, LA1207; LA1951, LA1131, LA1509, LA1708; LA1401, LA1050, LA1979, LA1725) | diameter, focal length at 587.6 nm, radius of curvature, centre thickness, edge thickness | see `glass.py` PCX | Thorlabs spec table "N-BK7 Plano-Convex Lenses (Uncoated)", https://www.thorlabs.com/newgrouppage9.cfm?objectgroup_id=112; LA1131 drawing 3249-E0W agrees (R25.8, 5.3, 2.0) | 2026-11-25 | sourced |
| lb-series | N-BK7 bi-convex lenses (LB1092, LB1014, LB1844, LB1187; LB1761, LB1471, LB1676, LB1945; LB1723, LB1630, LB1199, LB1862) | as la-series | see `glass.py` BCX | Thorlabs spec table "N-BK7 Bi-Convex Lenses, Uncoated", https://www.thorlabs.com/newgrouppage9.cfm?objectgroup_id=4847 | 2026-11-25 | sourced |
| lc-series | N-BK7 plano-concave lenses (LC1054, LC1439; LC1715, LC1120; LC1093) | as la-series; edge thickness given before the 0.2 mm chamfer | see `glass.py` PCV | Thorlabs spec table "N-BK7 Plano-Concave Lenses, Uncoated", https://www.thorlabs.com/n-bk7-plano-concave-lenses-uncoated | 2026-11-25 | sourced |
| ld-series | N-BK7 bi-concave lenses (LD1357; LD1464, LD1613); the catalogue has no Ø2 in N-BK7 bi-concave, and its shortest Ø1/2 in and Ø1 in items are N-SF11 | as la-series | see `glass.py` BCV | Thorlabs spec table "N-BK7 and N-SF11 Bi-Concave Lenses, Uncoated", https://www.thorlabs.com/n-bk7-and-n-sf11-bi-concave-lenses-uncoated | 2026-11-25 | sourced |
| lens-chamfer | lenses (and, estimated, mirrors and plates) | edge chamfer at 45 degrees | 0.2 | the lens spec tables: "Edge Thickness Given Before 0.2 mm at 45° Typical Chamfer"; the mirror and plate drawings give no chamfer | 2026-11-25 | sourced |
| pf-mirrors | protected silver flat mirrors PF05-03-P01, PF10-03-P01, PF20-03-P01 | diameter, thickness (12.7, 6.0; 25.4, 6.0; 50.8, 12.0) | see `glass.py` FLAT | Thorlabs drawings 7710-E0W, 7711-E0W, 7712-E0W, https://media.thorlabs.com/globalassets/items/p/pf/ | 2026-11-25 | sourced |
| cm254-mirrors | protected silver concave mirrors CM254-050/100/250-P01 | diameter 25.4; radius 100, 200, 500; centre thickness 6.0 (edge 6.8, 6.4, 6.2 REF) | see `glass.py` CONCAVE | Thorlabs drawings 17568-E0W, 17570-E0W, TTN153295-E0W, https://media.thorlabs.com/globalassets/items/c/cm/cm2/ | 2026-11-25 | sourced |
| bsw10 | 50:50 plate beam splitter BSW10 | diameter 25.4, centre thickness 5.0, wedge 30 arcmin | see `glass.py` PLATE | Thorlabs drawing 8673-E0W, https://media.thorlabs.com/globalassets/items/b/bs/bsw/bsw10/8673-E0W.pdf | 2026-11-25 | sourced |
| light-chords | glass light meshes | chords per curved face in the vector export's light mesh; a drawing choice, no dimension | 4 | measured: the light mesh within its triangle budget | 2026-11-25 | estimated |
| km100-plates | KM100 mount | front plate thickness (side view 0.33 in) | 8.4 | KM100 drawing 6628-E0W | 2026-11-25 | sourced |
| km05-plates | KM05 mount | front plate thickness (side view 0.31 in); gap | 7.9; 0.6 | KM05 drawing 2177-E0W; the gap is not dimensioned | 2026-11-25 | sourced |
| km05-adjuster | KM05 mount | 3/16-100 fine adjustment screw, major diameter 0.1875 in | 4.76 | KM05 drawing 2177-E0W names the thread | 2026-11-25 | sourced |
| km200-plates | KM200 mount | front plate thickness (0.40 in); gap between the plates (0.14 in nominal) | 10.2; 3.5 | KM200 drawing 6635-E0W | 2026-11-25 | sourced |
| km200-body | KM200 mount | the body square under the adjuster ears: the outline less one ear, as on the KM100 | 71.0 | not dimensioned on the KM200 drawing | 2026-11-25 | estimated |
| km-adjuster-thread | KM100, KM200 mounts | 1/4-80 adjuster screw, major diameter 0.25 in | 6.35 | KM100 and KM200 drawings name the thread | 2026-11-25 | sourced |
| km-shape | KM-class mounts | corner radius, spring slot length, slot width, slot centre in from the ear: fractions of the body square | 0.08; 0.29; 0.1; 0.08 | measured off the KM100 drawing's front view (slots about 17 x 4.5 mm) | 2026-11-25 | estimated |
| km-setscrew | KM-class mounts | 8-32 nylon-tipped setscrew that holds the optic, major diameter 0.164 in | 4.17 | KM100 drawing 6628-E0W names it | 2026-11-25 | sourced |
| lmr-shape | LMR-class lens mounts | the teardrop: the ring and its straight sides down to the flat foot; the edge chamfer | 0.5 | the outline from the LMR05, LMR1, LMR2 drawings (front views); the chamfer is not dimensioned | 2026-11-26 | estimated |
| sm-retaining-ring | SM05, SM1, SM2 retaining rings | thickness; inner diameter over the clear aperture (LMR1: 23.7 over 22.9); fit in the thread; set back from the face; spanner slot width and depth | 2.0; 0.8; 0.05; 0.3; 1.5, 1.0 | the 0.8 from the LMR1 drawing (section A-A, 23.7); the others not dimensioned | 2026-11-26 | estimated |
| ph-socket | PH post holders | the thumbscrew's hex socket across flats; its depth | 5.0; 3.0 | PH50/M drawing 23132-E0W names the 5 mm hex socket; the depth is not dimensioned | 2026-11-26 | sourced |
| ph-chamfer | PH post holders | chamfer at the top rim; at the bottom rim and the bore mouth | 0.8; 0.5 | scaled from the PH50/M drawing views; not dimensioned | 2026-11-26 | estimated |
| cap-screws | BA1S-class bases, CF125-class forks | socket head cap screw: head diameter, head height, thread (M6: 10, 6, 6; 1/4-20: 0.375 in, 0.25 in, 0.25 in) | see `posts.py` | ISO 4762 (M6) and ASME B18.3 (1/4-20) socket head cap screw tables | 2026-11-26 | sourced |
| cf125-cbore | CF125 clamping fork | counterbore of the slot: width, depth | 12.0; 4.0 | the drawing names it (for the cap screw and a washer) but gives no size | 2026-11-26 | estimated |
| ccm1 | CCM1-class 30 mm cage cube housing | side of the cube housing; optic centre above the bottom (0.75 in); SM1 internal thread on the four sides | 38.1; 19.05 | Thorlabs CCM1-BS013/M drawing TTN040048-E0W, https://media.thorlabs.com/globalassets/items/c/cc/ccm/ccm1-bs013_m/TTN040048-E0W.pdf (CCM1-PBS251/M drawing TTN040084-E0W shows the same housing) | 2026-12-05 | sourced |
| ccm1-cage | CCM1-class 30 mm cage cube housing | 4-40 tapped holes on a 30.0 mm square on each of the four sides; Ø2.4 location holes at the axis height, 31.2 apart | 30.0; 2.4, 31.2 | CCM1-BS013/M drawing TTN040048-E0W | 2026-12-05 | sourced |
| ccm5 | CCM5-class 16 mm cage cube housing | side of the cube housing; optic centre above the bottom; SM05 internal thread on the four sides; 4-40 tapped holes on 16.0 mm centres | 30.0; 16.3; 16.0 | Thorlabs CCM5-BS016/M drawing TTN040004-E0W, https://media.thorlabs.com/globalassets/items/c/cc/ccm/ccm5-bs016_m/TTN040004-E0W.pdf | 2026-12-05 | sourced |
| n4-40-minor | 4-40 UNC thread | basic minor diameter D1 = D - 1.082532 P | 2.157 | ASME B1.1 basic profile: 0.112 in - 1.082532 / 40 in = 0.08494 in | 2026-12-05 | sourced |
| cage-hole-depth | CCM-class housings | depth of a 4-40 cage hole; of a location hole | 5.0; 2.5 | not on the drawings | 2026-12-05 | estimated |
| ccm-chamfer | CCM-class housings | chamfer on the outer edges | 0.5 | the drawings show it, not dimensioned | 2026-12-05 | estimated |
| cube-1in | 25.4 mm beam splitter cubes (BS013, PBS251 class) | side of the cube | 25.4 | Thorlabs BS013 drawing 3618-E0W, https://media.thorlabs.com/globalassets/items/b/bs/bs0/bs013/3618-E0W.pdf; PBS251 drawing 19034-E0W, https://media.thorlabs.com/globalassets/items/p/pb/pbs/pbs251/19034-E0W.pdf | 2026-12-05 | sourced |
| cube-20mm | 20 mm beam splitter cubes (BS016, PBS201 class), the cube of a CCM5-class housing | side of the cube | 20.0 | Thorlabs BS016 drawing 3621-E0W, https://media.thorlabs.com/globalassets/items/b/bs/bs0/bs016/3621-E0W.pdf; PBS201 drawing 19030-E0W, https://media.thorlabs.com/globalassets/items/p/pb/pbs/pbs201/19030-E0W.pdf | 2026-12-05 | sourced |
| cube-coating | beam splitter cubes | the coating on the diagonal, drawn as a sheet inside the glass: its thickness; its inset from the faces | 0.1; 0.3 | appearance only: two prisms that touch on one plane would flicker in a render | 2026-12-05 | estimated |
