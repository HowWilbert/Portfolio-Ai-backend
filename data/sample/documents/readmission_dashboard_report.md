# Patient Readmission Dashboard: Internship Report

FICTIONAL SAMPLE DOCUMENT for development and testing. Author: Jordan Sample (fictional). Internship project at Acme Health Analytics (fictional), June 2025 to July 2025.

## Background

Acme Health Analytics helps hospitals understand patient outcomes. During my internship as a Data Analyst Intern, the operations team asked for a dashboard that tracks how many patients are readmitted within 30 days of discharge, broken down by hospital department, so that departments with unusually high readmission rates can be investigated.

## Data and SQL Model

The source data came from an anonymised hospital admissions database containing about 180,000 admission records. I wrote SQL transformations that link each admission to the patient's previous discharge, using window functions to find the time between consecutive stays, and built summary tables of 30-day readmission rates per department and per month. Data quality checks flagged admissions with missing discharge dates, which were excluded and reported to the data owners.

## Dashboard

The dashboard was built in Power BI on top of the SQL summary tables. It shows the overall 30-day readmission rate, a trend line by month, and a department comparison chart with filters for age group and admission type. A short Python script with pandas validated the dashboard figures against the raw data before each release.

## My Contribution

I wrote the SQL transformations and data quality checks, designed and built the Power BI dashboard, and presented it to the operations team at the end of the internship. A senior analyst defined the official readmission metric and reviewed my SQL. Hospital staff, not me, decided which departments to investigate.

## Outcome

The operations team adopted the dashboard for its monthly review meetings. The analysis highlighted two departments whose readmission rates were consistently above the hospital average. No machine learning models were built in this project; the work was descriptive analytics only.
