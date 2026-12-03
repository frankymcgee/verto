# Annual asset scheduling

1. Open Planner and select **Annual**, a company, and **Assets**. The Projects
   timeline and the Assets grid scroll together. Search by asset name, ID, or
   category to narrow the asset grid.
2. Select an empty day or **Book asset**. A booking requires a project from
   the asset's company. You can also link a project task and a Shift Location.
3. Choose **Maintenance** or **Unavailable** to reserve dates for work or
   downtime. These blocks are entered in Planner as asset allocations.
4. Select an allocation span to review it. Users with write access can edit
   it or cancel it. Cancelled allocations remain on record and free the dates.

Allocations reserve whole days, including the start and end dates. The server
rejects overlapping bookings or blocks for the same asset. ERPNext Asset
records are the source of the asset names, categories and current status.
Assets marked In Maintenance or Out of Order cannot receive new bookings.
ERPNext maintenance status does not populate dated blocks automatically.

The site needs the Verto migration to create **Verto Asset Allocation**. By
default Planner Managers and System Managers can create and edit allocations.
Planner Users can view them. Normal Asset, Company, Project, Task and Shift
Location permissions still apply.
