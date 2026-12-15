# User personas and primary use cases

| | |
|---|---|
| Issue | #7 (step S1) |
| Status | Draft, awaiting supervisor review |
| Source | Project proposal: Problem Definition §3 (context and users), Solution Plan Table 3 (scope tiers), Methodology S1 |
| Used by | #8 functional and non-functional requirements |

This document describes who IONOLANDER is for and what they need to do with it. Every later requirement (#8) should trace back to a use case here.

**Scope tiers** (from proposal Table 3):

| Tier | Meaning |
|---|---|
| **Core** | Term 1, committed by the end-of-term report (M3, 25 Dec 2026) |
| **Planned** | Term 2, confirmed in the term work plan (M4, 5 Mar 2027) |
| **Future** | Not scheduled; considered at review R2 or after the core is stable |

---

## 1. Personas

The personas are composites built from the user groups named in the proposal. They are not real people. Their details are assumptions that the supervisor review should confirm or correct.

### P1: Ionosphere researcher (IONOLAB)

| | |
|---|---|
| Role | PhD student or researcher in the IONOLAB group |
| Expertise | High in ionospheric physics, GNSS-TEC and IRI/IRI-Plas; moderate in programming |
| Goal | Understand how the ionosphere behaved during a specific event, and check how far the products from different centres agree |
| Typical tasks | Pick a storm and step through it in time; compare the F2 peak height and VTEC before and during the storm; check each product's uncertainty; produce figures and animations for papers and talks |
| Pain points today | Products come in different formats, resolutions and latencies; 3D tomography results are examined offline as static cross-sections; comparing products is manual work |
| Success looks like | The structure of a storm is visible in 3D in minutes, with source and uncertainty shown next to the values |

### P2: Observatory or operations engineer (e.g. DAG)

| | |
|---|---|
| Role | Engineer or technical staff at an observatory or GNSS station, such as the Eastern Anatolia Observatory (DAG) |
| Expertise | High in their own systems (GNSS timing, positioning, radio and satellite links); low in ionospheric physics |
| Goal | Find out whether an anomaly at their site (timing jump, positioning error, link drop) coincides with an ionospheric disturbance |
| Typical tasks | Select their site; look at VTEC and its uncertainty there around a given time; check the Kp index for storm conditions |
| Pain points today | Space-weather information is spread across many sites and assumes expert knowledge |
| Success looks like | Answering "was the ionosphere disturbed over us at that time?" without help from a specialist |

Note: in the initial scope the platform works with **archived** events, so P2 gets after-the-fact analysis, not live alerts (near-real-time operation is a future enhancement).

### P3: Student or instructor

| | |
|---|---|
| Role | Undergraduate or graduate student in ionospheric physics, satellite navigation or remote sensing; or the instructor of such a course |
| Expertise | Low to moderate in the physics; comfortable with web applications |
| Goal | Build intuition for the 3D structure of the ionosphere and how it changes over the day and during storms |
| Typical tasks | Rotate the globe; play the day–night cycle; turn layers on and off; read a vertical profile and find the F2 peak; compare a quiet day with a storm in class |
| Pain points today | Textbook figures are static and 2D; research tools need installation and expertise |
| Success looks like | Runs in a browser without installation; the interface explains what is shown and that the 3D density is a model-based estimate |

### P4: External researcher or data user

| | |
|---|---|
| Role | Researcher outside IONOLAB, anywhere in the world (space weather, GNSS, radio propagation) |
| Expertise | High in their own field; variable in ionospheric products |
| Goal | Get harmonized, documented ionospheric data for a region and time without writing a parser per product |
| Typical tasks | Look up which products cover an event and how they were produced; download VTEC maps, profiles or volumes through the REST API; cite the sources correctly |
| Pain points today | Each product has its own format, archive and access rules |
| Success looks like | One API with consistent coordinates and units, clear provenance and attribution notes |

---

## 2. Use cases

The first four are the primary use cases listed in the proposal (Methodology, S1). UC-5 and UC-6 follow from the proposal's transparency goal and its REST API output.

### UC-1: View the global 3D ionosphere at a selected time

| | |
|---|---|
| Primary personas | P1, P3 (also P2, P4) |
| Preconditions | At least one archived event has been processed for the selected product |
| Tier | **Core** (globe, volume rendering, time animation, source and date labels); horizontal and vertical slices are **Planned** |

**Main flow**
1. The user opens the web application; the globe is shown with the default event and product.
2. The user selects a product (e.g. IGS GIM) and an event.
3. The user picks a time with the time slider, or plays the animation.
4. The system renders the 3D electron density estimate on the globe and labels the layer with its source, product type and date.
5. The user rotates and zooms the globe and changes opacity and altitude range.

**Alternative flows**
- 2a. No data for the selected product and time: the system says so and offers the nearest available epoch.
- 4a. The browser does not support WebGL2: the system shows an explanatory message instead of a blank view.

**Outcome** The user sees the 3D structure of the ionosphere at that time, labelled as a VTEC-scaled model estimate, not a tomographic reconstruction.

### UC-2: Compare a quiet day with a storm

| | |
|---|---|
| Primary personas | P1, P3 |
| Preconditions | A quiet-day event and a storm event are both in the event catalogue (#10) |
| Tier | **Core**: switching between archived events and animating each; **Planned**: Kp timeline for finding storm intervals; **Future**: side-by-side comparison mode |

**Main flow**
1. The user selects a storm event (e.g. 10–11 May 2024).
2. The user finds the storm interval (in Term 2, on the Kp timeline).
3. The user plays the animation and notes the structures (e.g. uplift of the F2 layer, TEC enhancement or depletion).
4. The user switches to a quiet-day event at the same local time and repeats.

**Outcome** The user can describe how the storm changed the ionosphere compared with quiet conditions.

**Limitation** Until comparison mode exists (future), the two states are viewed one after the other, not side by side.

### UC-3: Inspect the vertical profile and VTEC at a selected location

| | |
|---|---|
| Primary personas | P2, P1 (also P3) |
| Preconditions | An event is loaded |
| Tier | **Planned** (profile panel and VTEC time series at a location); slant TEC and range delay along a line of sight are **Planned, if performance allows** |

**Main flow**
1. The user clicks a location on the globe or enters coordinates (e.g. DAG).
2. The system shows the vertical electron density profile above that location with NmF2 and hmF2 marked.
3. The system shows the VTEC time series at that location over the event, with a marker at the selected time.
4. The system shows the values at the selected time with their uncertainty and the contributing products.

**Alternative flows**
- 2a. The location is in a region with few observations (ocean, polar): the values are shown with a higher uncertainty and a note that they rely largely on models.

**Outcome** The user has location-specific quantitative values with their uncertainty and source.

### UC-4: Export images and data

| | |
|---|---|
| Primary personas | P1, P3, P4 |
| Preconditions | A view or a location query is open |
| Tier | **Future** (export and shareable views are listed under possible future enhancements in Table 3); programmatic data download is covered by UC-6 (**Core**) |

**Main flow**
1. The user saves the current 3D view as an image, or the animation as a video, for a paper or a lecture.
2. The user downloads the profile, VTEC time series or map shown on screen as a data file, with source and attribution metadata.
3. The user copies a link that reopens the same view (event, time, product, camera).

**Outcome** Figures and data can be reused outside the application with correct attribution.

**Open point** The proposal lists this as a primary use case but schedules export as a future enhancement. See [open questions](#5-open-questions-for-the-supervisor-review).

### UC-5: Check the source, latency and uncertainty of what is shown

| | |
|---|---|
| Primary personas | P1, P4 (also P2) |
| Preconditions | A layer is displayed |
| Tier | **Core**: source and date labels on every layer; **Planned**: uncertainty overlay (σf) and the list of contributing products after uncertainty-weighted merging |

**Main flow**
1. The user opens the information for the active layer.
2. The system shows the product, provider, product type (e.g. final or rapid), resolution, epoch and publication delay.
3. The user turns on the uncertainty overlay; regions with higher uncertainty are marked.

**Outcome** The user can judge how far to trust the values in each region.

### UC-6: Access harmonized data through the API

| | |
|---|---|
| Primary personas | P4 (also P1) |
| Preconditions | The API service is running |
| Tier | **Core**: API prototype (datasets, times, volumes, indices); **Planned**: extended profile and map endpoints, OpenAPI documentation |

**Main flow**
1. The user reads the API documentation.
2. The user lists the available datasets and epochs.
3. The user requests a volume, a VTEC map, a profile or the indices for a time (and location).
4. The system returns the data with units, grid definition, provenance and attribution metadata.

**Outcome** Users can work with the harmonized data in their own tools.

---

## 3. User stories

Format: *As a …, I want …, so that …*. IDs are stable so that requirements (#8) can refer to them.

| ID | Persona | User story | Use case | Tier |
|---|---|---|---|---|
| US-1 | P3 | As a student, I want to open the application in my browser without installing anything, so that I can use it in class and at home. | UC-1 | Core |
| US-2 | P1 | As a researcher, I want to see the 3D electron density for a selected archived event on a globe, so that I can see its spatial structure at once. | UC-1 | Core |
| US-3 | P1 | As a researcher, I want to animate the volume over time with a slider and play control, so that I can follow how a disturbance develops. | UC-1, UC-2 | Core |
| US-4 | P1 | As a researcher, I want to choose which product (IGS GIM, MAPGPS or IMPC) the volume is built from, so that I can compare what each product shows. | UC-1, UC-2 | Core |
| US-5 | P3 | As a student, I want to be told that the 3D density is a model-based estimate scaled to observed VTEC, so that I do not mistake it for a measurement. | UC-1, UC-5 | Core |
| US-6 | P4 | As an external researcher, I want every layer to show its source, product type and date, so that I know what I am looking at and how to cite it. | UC-5 | Core |
| US-7 | P4 | As an external researcher, I want to request volumes and indices for an event through a REST API, so that I can analyse them in my own tools. | UC-6 | Core |
| US-8 | P1 | As a researcher, I want to switch between a quiet-day event and a storm event, so that I can compare their structure. | UC-2 | Core |
| US-9 | P1 | As a researcher, I want to see the Kp index on the timeline, so that I can find and jump to storm intervals. | UC-2 | Planned |
| US-10 | P2 | As an observatory engineer, I want to click my site and see the vertical profile with hmF2 and NmF2 marked, so that I can see the ionosphere above us at a given time. | UC-3 | Planned |
| US-11 | P2 | As an observatory engineer, I want the VTEC time series at my site over an event, so that I can compare it with the times of our anomalies. | UC-3 | Planned |
| US-12 | P1 | As a researcher, I want horizontal and vertical slices through the volume, so that I can inspect the structure at a given altitude or along a meridian. | UC-1 | Planned |
| US-13 | P1 | As a researcher, I want an uncertainty overlay and the list of contributing products for each value, so that I can tell observed regions from model-filled ones. | UC-3, UC-5 | Planned |
| US-14 | P1 | As a researcher, I want a merged field that weights products by their uncertainty, so that I get one best estimate with its uncertainty. | UC-1, UC-5 | Planned |
| US-15 | P2 | As an observatory engineer, I want the slant TEC and range delay along a line of sight from my site, so that I can estimate the effect on a GNSS signal. | UC-3 | Planned (if performance allows) |
| US-16 | P1 | As a researcher, I want to export the current view as an image or animation, so that I can use it in papers and talks. | UC-4 | Future |
| US-17 | P4 | As an external researcher, I want to download the profile or time series on screen as a data file with attribution, so that I can reuse it. | UC-4 | Future |
| US-18 | P3 | As an instructor, I want a shareable link that reopens the same view, so that students see exactly what I prepared. | UC-4 | Future |
| US-19 | P1 | As a researcher, I want two events or products side by side, so that I can compare them directly. | UC-2 | Future |
| US-20 | P2 | As an observatory engineer, I want near-real-time maps for my region, so that I can monitor current conditions instead of past events. | UC-3 | Future |
| US-21 | P3 | As a Turkish-speaking student, I want the interface in Turkish, so that I can focus on the content. | UC-1 | Future |

---

## 4. Traceability: use cases to scope tiers

Every use case maps to at least one tier (acceptance criterion of #7).

| Use case | Core (Term 1) | Planned (Term 2) | Future | Solution steps |
|---|---|---|---|---|
| UC-1 View 3D ionosphere | Globe, volume rendering, time animation, product choice, labels (US-1–5) | Slices, merged field (US-12, US-14) | Turkish interface (US-21) | S4, S6, S7, S9 |
| UC-2 Quiet day vs storm | Switch between archived events (US-8) | Kp timeline (US-9) | Comparison mode (US-19) | S1 (#10), S6, S9 |
| UC-3 Profile and VTEC at a location | – | Profile panel, VTEC time series, uncertainty, slant TEC (US-10, US-11, US-13, US-15) | Near-real-time layer (US-20) | S4, S8, S9 |
| UC-4 Export images and data | – (data via API, see UC-6) | – | Image, data and link export (US-16–18) | – |
| UC-5 Source, latency, uncertainty | Source and date labels (US-5, US-6) | Uncertainty overlay (US-13) | – | S3, S8, S9 |
| UC-6 Data through the API | API prototype (US-7) | Extended endpoints, OpenAPI | – | S5, S8, S12 |

---

## 5. Open questions for the supervisor review

1. **Export (UC-4).** The proposal names export as a primary use case but schedules it as a future enhancement. Should a minimal export (image of the current view, CSV of the profile) move to the planned tier?
2. **Personas.** Are these the right four user groups? Is P2 (observatory engineer) realistic for archived data only, or is it mainly a future, near-real-time user?
3. **Events.** Which quiet day should be paired with the 17 March 2015 and 10–11 May 2024 storms (#10)?
4. **Usability study.** Should the task scenarios for the SUS study (S11) be taken directly from UC-1 to UC-3?
5. **Language.** Is a Turkish interface needed for the usability study participants, or can it stay a future item?

## 6. Review

| Date | Reviewer | Outcome |
|---|---|---|
| | Supervisor | Pending |
| | Team member | Pending (pull request review) |
