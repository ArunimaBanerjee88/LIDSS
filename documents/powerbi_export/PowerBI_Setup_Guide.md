# LIDSS Power BI Desktop Quickstart Guide
**Project:** Education Industry in southern india (`PRJ-72F46368`)  
**Theme:** EY Executive Brand (Yellow `#FFE600`, Deep Blue `#1E2A38`, Black `#181818`)

## How to Import into Power BI Desktop:
1. Open **Power BI Desktop**.
2. Click **Get Data** -> **Text/CSV** -> Select `Fact_Scorecard.csv`, `Dim_Location.csv`, `Dim_Parameters.csv`, `Dim_Project.csv`.
3. In Model View, create relationships:
   - `Fact_Scorecard[location_name]` -> `Dim_Location[location_name]`
   - `Fact_Scorecard[metric_code]` -> `Dim_Parameters[metric_code]`
   - `Fact_Scorecard[project_id]` -> `Dim_Project[project_id]`
4. Go to **View** -> **Themes** -> **Browse for Themes** -> Select `EY_PowerBI_Theme.json`.
5. Copy DAX measures from `LIDSS_PowerBI_Measures.dax`.
