# Annual asset scheduling

1. Open Planner and select **Annual**, a company, and **Assets**. The Projects
   timeline and the Assets grid scroll together. Search by asset name, ID, or
   category to narrow the grid. ERPNext Vehicle records for the selected company
   appear alongside Assets, with the registration, make and model. You need
   read permission for each register you want to see.
2. Select an empty day or **Book asset**. The project is optional and is listed by name. If you select one, it must
   belong to the resource's company, and you can also select a task from it.
   You can add a Shift Location with or without a project.
3. Choose **Maintenance** or **Unavailable** to reserve dates for work or
   downtime. These blocks are entered in Planner as asset allocations.
4. Hover over an allocation span to see its resource, project, task, site,
   dates and notes. The card's left edge uses the allocation colour. Booking
   bars use the project name, then the site, then **Booking**.
   Select a span to open the allocation. Users with write access can edit
   it or cancel it. Cancelled allocations remain on record and free the dates.

Allocations reserve whole days, including the start and end dates. The server
rejects overlapping bookings or blocks for the same asset or vehicle. ERPNext Asset
records are the source of the asset names, categories and current status.
A Vehicle and an Asset are scheduled independently, so use one register entry
for a unit that exists in both registers.
Assets marked In Maintenance or Out of Order cannot receive new bookings.
ERPNext maintenance status does not populate dated blocks automatically.

The site needs the Verto migration to create **Verto Asset Allocation**. By
default Planner Managers and System Managers can create and edit allocations.
Planner Users can view them. Normal Asset, Company, Project, Task and Shift
Location permissions still apply.

### If vehicles are missing

Check that the scheduler has **Read** permission for the **Vehicle** DocType
and that each Vehicle's **Company** matches the Planner company. On a site with
one company, readable vehicles with a blank Company appear under that company.
On a multi-company site, set the Company on each Vehicle before scheduling it.
