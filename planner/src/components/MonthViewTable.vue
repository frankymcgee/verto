<template>
  <PlannerTableSurface>
  <div
    ref="scroller"
    class="rounded-6 border overflow-auto"
    :class="loading && 'animate-pulse pointer-events-none'"
    @scroll="onHScroll"
    :style="maxHeightPx ? { maxHeight: maxHeightPx + 'px' } : {}"
  >
    <table class="border-separate border-spacing-0">
      <thead>
        <tr class="sticky top-0 bg-white z-10">
          <!-- Employee Search -->
          <th class="p-2 border-b">
            <MultiSelect
              :options="employeeSearchOptions"
              v-model="employeeSearch"
              placeholder="Search Employee"
              label="Employees"
            />
          </th>

          <!-- Day/Date Row -->
          <th
            v-for="(day, idx) in daysOfMonth"
            :key="idx"
            class="font-medium border-b"
            :class="{ 'border-l': idx }"
          >
            {{ day.dayName }} {{ dayjs(day.date).format("DD") }}
          </th>
        </tr>
      </thead>
      <tbody>
        <tr v-for="(employee, rowIdx) in employees" :key="employee.name">
          <!-- Employee Column -->
          <td
            v-if="
              !employeeSearch?.length ||
              employeeSearch?.includes(employee?.name)
            "
            class="group cursor-pointer px-2 py-7 z-[5]"
            @click="profileEmployee = { name: employee.name, label: employee.employee_name }"
            :style="{ boxShadow: `inset 4px 0 0 ${employeeAccentColor(employee)}` }"
            :class="{ 'border-t': rowIdx }"
          >
            <div class="flex" :class="!employee.designation && 'items-center'">
              <Avatar
                :label="employee.employee_name"
                :image="employee.image"
                size="2xl"
              />
              <div class="flex flex-col ml-2 my-0.5 truncate">
                <button type="button" class="block max-w-full truncate text-left text-base-medium underline-offset-2 group-hover:underline">
                  {{ employee.employee_name }}
                </button>
                <div class="mt-auto text-xs text-gray-500 truncate">
                  {{ employee.designation }}
                </div>
              </div>
            </div>
          </td>

          <!-- Events -->
          <td
            v-if="
              !employeeSearch?.length ||
              employeeSearch?.includes(employee?.name)
            "
            v-for="(day, colIdx) in daysOfMonth"
            :key="colIdx"
            class="p-1.5"
            :class="{
              'border-l': colIdx,
              'border-t': rowIdx,
              'align-top': events.data?.[employee.name]?.[day.date],
              'align-middle bg-blue-50':
                events.data?.[employee.name]?.[day.date]?.holiday,
              'align-middle bg-pink-50':
                events.data?.[employee.name]?.[day.date]?.leave,
              'bg-gray-50':
                dropCell.employee === employee.name &&
                dropCell.date === day.date &&
                !(
                  isHolidayOrLeave(employee.name, day.date) ||
                  hasSameShift(employee.name, day.date)
                ),
            }"
            @mouseenter="
              hoveredCell.employee = employee.name;
              hoveredCell.date = day.date;
            "
            @mouseleave="
              hoveredCell.employee = '';
              hoveredCell.date = '';
            "
            @dragover.prevent
            @dragenter="
              dropCell.employee = employee.name;
              dropCell.date = day.date;
            "
            @drop="
              () => {
                if (!(
                  isHolidayOrLeave(employee.name, day.date) ||
                  hasSameShift(employee.name, day.date)
                )) {
                  loading = true;
                  swapShift.submit();
                }
              }
            "
          >
            <!-- Holiday -->
            <div
              v-if="events.data?.[employee.name]?.[day.date]?.holiday"
              class="blocked-cell"
            >
              <div
                v-html="
                  events.data[employee.name][day.date].weekly_off
                    ? '<strong>WO</strong>'
                    : events.data[employee.name][day.date].description
                "
              ></div>
            </div>

            <!-- Leave -->
            <button
              v-else-if="events.data?.[employee.name]?.[day.date]?.leave"
              type="button"
              class="blocked-cell w-full"
              @click.stop="
                selectedLeaveApplication = events.data[employee.name][day.date].leave;
                showLeaveApplicationDialog = true;
              "
            >
              {{ events.data[employee.name][day.date].leave_type }}
            </button>

            <!-- Shifts -->
            <div
              v-else
              class="flex flex-col space-y-1.5 translate-x-0 translate-y-0"
            >
              <div
                v-for="shift in events.data?.[employee.name]?.[day.date]"
                @mouseenter="
                  hoveredCell.shift = shift.name;
                  hoveredCell.shift_type = shift.shift_type;
                  hoveredCell.shift_location = shift.shift_location;
                  hoveredCell.shift_status = shift.status;
                  hoveredCell.custom_project = shift.custom_project || '';
                  hoveredCell.custom_project_designation = shift.custom_project_designation || '';
                "
                @mouseleave="
                  hoveredCell.shift = '';
                  hoveredCell.shift_type = '';
                  hoveredCell.shift_location = '';
                  hoveredCell.shift_status = '';
                  hoveredCell.custom_project = '';
                  hoveredCell.custom_project_designation = '';
                "
                @dragenter="dropCell.shift = shift.name"
                @dragleave="dropCell.shift = ''"
                :draggable="true"
                @dragstart="
                  (event) => {
                    isDragging = true;
                    if (event.dataTransfer) {
                      event.dataTransfer.effectAllowed = 'move';
                    }
                  }
                "
                @dragend="
                  isDragging = false;
                  if (!loading)
                    dropCell = { employee: '', date: '', shift: '' };
                "
                class="rounded-4 border-2 p-2 cursor-pointer"
                :class="[
                  shift.status === 'Inactive' && 'border-dashed',
                  dropCell.employee === employee.name &&
                    dropCell.date === day.date &&
                    dropCell.shift === shift.name &&
                    !hasSameShift(employee.name, day.date) &&
                    'scale-105',
                  hoveredCell.employee === employee.name &&
                    hoveredCell.date === day.date &&
                    hoveredCell.shift === shift.name &&
                    dropCell.employee &&
                    'opacity-0',
                ]"
                :style="{
                  borderColor: shiftBorderColor(shift, day.date),
                  backgroundColor:
                    shift.status === 'Active'
                      ? colors[shift.color as Color][50]
                      : 'white',
                }"
                @click="
                  shiftAssignment = shift.name;
                  showShiftAssignmentDialog = true;
                "
              >
                <div
                  class="truncate mb-1.5 pointer-events-none text-base-medium"
                >
                  {{ shift["shift_type"] }}
                </div>
                <div
                  class="text-xs text-gray-500 pointer-events-none space-y-1.5"
                >
                  <div class="flex items-center space-x-1">
                    <Icon
                      icon="lucide-clock"
                      class="text-gray-400"
                      style="height: 0.82rem; width: 0.82rem"
                    />
                    <span>
                      {{ shift["custom_project_name"] }}
                    </span>
                  </div>
                  <div
                    v-if="shift['shift_location']"
                    class="flex items-center space-x-1"
                  >
                    <Icon
                      icon="lucide-map-pin"
                      class="text-gray-400"
                      style="height: 0.82rem; width: 0.82rem"
                    />
                    <span>{{ shift["shift_location"] }}</span>
                  </div>
                </div>
              </div>

              <!-- Add Shift -->
              <Button
                variant="outline"
                icon="lucide-plus"
                class="border-2 active:bg-white w-full"
                :class="
                  hoveredCell.employee === employee.name &&
                  hoveredCell.date === day.date &&
                  !dropCell.employee
                    ? 'visible'
                    : 'invisible'
                "
                @click="
                  shiftAssignment = '';
                  showShiftAssignmentDialog = true;
                "
              />
            </div>
          </td>
        </tr>
      </tbody>
    </table>
  </div>
  </PlannerTableSurface>

  <LeaveApplicationDialog
    ref="leaveApplicationDialog"
    v-model="showLeaveApplicationDialog"
    :isDialogOpen="showLeaveApplicationDialog"
    :leaveApplicationName="selectedLeaveApplication"
    :company="employeeFilters.company"
    @fetchEvents="void events.fetch().catch(() => {})"
  />
  <EmployeeProfileDialog v-if="profileEmployee" :key="profileEmployee.name" :employee="profileEmployee" @close="profileEmployee = null" />
  <ShiftAssignmentDialog
    v-model="showShiftAssignmentDialog"
    :isDialogOpen="showShiftAssignmentDialog"
    :shiftAssignmentName="shiftAssignment"
    :selectedCell="{ employee: hoveredCell.employee, date: hoveredCell.date }"
    :employees="employees"
    @fetchEvents="
      void events.fetch().catch(() => {});
      showShiftAssignmentDialog = false;
    "
  />
</template>

<script setup lang="ts">
import EmployeeProfileDialog from "./EmployeeProfileDialog.vue";
import { coalesceResource } from "../utils/coalesceResource";
import { ref, computed, watch, onBeforeUnmount } from "vue";
import colors from "tailwindcss/colors";
import { Avatar, MultiSelect, Icon, createResource } from "frappe-ui";
import { Dayjs } from "dayjs";

import { dayjs, raiseToast } from "../utils";
import { useEmployeeAppearance } from "../utils/employeeAppearance";
import { EmployeeFilters, ShiftFilters } from "../views/MonthView.vue";
import ShiftAssignmentDialog from "./ShiftAssignmentDialog.vue";
import { warmRosterReadiness, type RosterShift } from "../utils/rosterReadiness";
import LeaveApplicationDialog from "./LeaveApplicationDialog.vue";
import PlannerTableSurface from "./PlannerTableSurface.vue";

interface Holiday {
  holiday: string;
  description: string;
  weekly_off: 0 | 1;
}

interface HolidayWithDate extends Holiday {
  holiday_date: string;
}

interface Leave {
  leave: string;
  leave_type: string;
}

interface LeaveApplication extends Leave {
  from_date: string;
  to_date: string;
}

type Color =
  | "blue"
  | "cyan"
  | "fuchsia"
  | "green"
  | "lime"
  | "orange"
  | "pink"
  | "red"
  | "violet"
  | "yellow";

type Shift = {
  [
    K in
      | "name"
      | "shift_type"
      | "status"
      | "start_time"
      | "end_time"
      | "shift_location"
      | "custom_project_name"
      | "custom_project"
      | "custom_project_designation"
      | "note"
  ]: string;
} & {
  note: string | null;
  color: Color;
};

interface ShiftAssignment extends Shift {
  start_date: string;
  end_date: string;
}

type Events = Record<
  string,
  (HolidayWithDate | LeaveApplication | ShiftAssignment)[]
>;
type MappedEvents = Record<string, Record<string, Holiday | Leave | Shift[]>>;

const emit = defineEmits<{ (e: "hscroll", left: number): void }>();
const scroller = ref<HTMLDivElement | null>(null);

const hasNote = (note: string | null | undefined) =>
  typeof note === "string" && note.trim().length > 0;

const shiftBorderColor = (shift: Shift, dayDate: string) => {
  if (hasNote(shift.note)) return colors.red[500];
  return hoveredCell.value.shift === shift.name &&
    hoveredCell.value.date === dayDate
    ? colors[shift.color][300]
    : colors[shift.color][200];
};

function onHScroll() {
  if (scroller.value) emit("hscroll", scroller.value.scrollLeft);
}

const props = defineProps<{
  firstOfMonth: Dayjs;
  employees: ({
    [K in "name" | "employee_name" | "designation" | "image"]: string;
  } & { employment_type?: string | null })[];
  employeeFilters: { [K in keyof EmployeeFilters]?: string };
  shiftFilters: { [K in keyof ShiftFilters]?: string };
  maxHeightPx?: number;
}>();

const loading = ref(true);
const { employeeAccentColor } = useEmployeeAppearance();
const isDragging = ref(false);
const employeeSearch = ref<string[]>([]);
const shiftAssignment = ref<string>();
const showShiftAssignmentDialog = ref(false);
const showLeaveApplicationDialog = ref(false);
const selectedLeaveApplication = ref("");
const leaveApplicationDialog = ref<InstanceType<typeof LeaveApplicationDialog>>();
const hoveredCell = ref({
  employee: "",
  date: "",
  shift: "",
  shift_type: "",
  shift_location: "",
  shift_status: "",
  custom_project: "",
  custom_project_designation: "",
});
const dropCell = ref({ employee: "", date: "", shift: "" });

const daysOfMonth = computed(() => {
  const daysOfMonth = [];
  for (let i = 1; i <= props.firstOfMonth.daysInMonth(); i++) {
    const date = props.firstOfMonth.date(i);
    daysOfMonth.push({
      dayName: date.format("ddd"),
      date: date.format("YYYY-MM-DD"),
    });
  }
  return daysOfMonth;
});

const employeeSearchOptions = computed(() => {
  return props.employees.map(
    (employee: { name: string; employee_name: string }) => ({
      value: employee.name,
      label: `${employee.name}: ${employee.employee_name}`,
    }),
  );
});

watch(
  () => [props.firstOfMonth, props.employeeFilters, props.shiftFilters],
  () => {
    loading.value = true;
    void events.fetch().catch(() => {});
  },
  { deep: true },
);

watch(loading, (val) => {
  if (!val) dropCell.value = { employee: "", date: "", shift: "" };
});

const isHolidayOrLeave = (employee: string, day: string) =>
  events.data?.[employee]?.[day]?.holiday ||
  events.data?.[employee]?.[day]?.leave;

const hasSameShift = (employee: string, day: string) =>
  Array.isArray(events.data?.[employee]?.[day]) &&
  events.data?.[employee]?.[day].some(
    (shift: Shift) =>
      shift.shift_type === hoveredCell.value.shift_type &&
      shift.shift_location === hoveredCell.value.shift_location &&
      (shift.custom_project || "") === hoveredCell.value.custom_project &&
      (shift.custom_project_designation || "") === hoveredCell.value.custom_project_designation &&
      shift.status === hoveredCell.value.shift_status,
  );

// RESOURCES

let warmedReadiness = false
const events = coalesceResource(createResource({
  url: "verto.api.planner.get_events",
  auto: false,
  makeParams() {
    return {
      month_start: props.firstOfMonth.format("YYYY-MM-DD"),
      month_end: props.firstOfMonth.endOf("month").format("YYYY-MM-DD"),
      employee_filters: props.employeeFilters,
      shift_filters: props.shiftFilters,
    };
  },
  onSuccess() {
    loading.value = false;
  },
  onError(error: { messages: string[] }) {
    loading.value = false;
    raiseToast("error", error.messages[0]);
  },
  transform: (data: Events) => {
    if (!warmedReadiness) {
      warmedReadiness = true;
      warmRosterReadiness(Object.entries(data || {}).flatMap(([employee, rows]) =>
        Object.values(rows).filter((row) => 'start_date' in row).map((row) => [employee, row as RosterShift]),
      ));
    }
    const mappedEvents: MappedEvents = {};
    for (const employee in data) {
      mapEventsToDates(data, mappedEvents, employee);
    }
    return mappedEvents;
  },
}));
void events.fetch().catch(() => {}); // onError already reports a failed dataset.
onBeforeUnmount(() => events.disposeRefresh());

const liveBusy = computed(() => isDragging.value || swapShift.loading || leaveApplicationDialog.value?.busy);
defineExpose({ events, liveBusy });

const swapShift = createResource({
  url: "verto.api.planner.swap_shift",
  makeParams() {
    return {
      src_shift: hoveredCell.value.shift,
      src_date: hoveredCell.value.date,
      tgt_employee: dropCell.value.employee,
      tgt_date: dropCell.value.date,
      tgt_shift: dropCell.value.shift,
    };
  },
  onSuccess: () => {
    raiseToast(
      "success",
      `Shift ${dropCell.value.shift ? "swapped" : "moved"} successfully!`,
    );
    void events.fetch().catch(() => {});
  },
  onError(error: { messages: string[] }) {
    loading.value = false;
    raiseToast("error", error.messages[0]);
  },
});

const mapEventsToDates = (
  data: Events,
  mappedEvents: MappedEvents,
  employee: string,
) => {
  mappedEvents[employee] = {};
  for (let d = 1; d <= props.firstOfMonth.daysInMonth(); d++) {
    const date = props.firstOfMonth.date(d);
    const key = date.format("YYYY-MM-DD");

    for (const event of Object.values(data[employee])) {
      let result: Holiday | Leave | undefined;
      if ("holiday" in event) {
        result = handleHoliday(event, date);
        if (result) {
          mappedEvents[employee][key] = result;
          break;
        }
      } else if ("leave" in event) {
        result = handleLeave(event, date);
        if (result) {
          mappedEvents[employee][key] = result;
          break;
        }
      } else handleShifts(event, date, mappedEvents, employee, key);
    }
    sortShiftsByStartTime(mappedEvents, employee, key);
  }
};

const handleHoliday = (event: HolidayWithDate, date: Dayjs) => {
  if (date.isSame(event.holiday_date)) {
    return {
      holiday: event.holiday,
      description: event.description,
      weekly_off: event.weekly_off,
    };
  }
};

const handleLeave = (event: LeaveApplication, date: Dayjs) => {
  if (
    dayjs(event.from_date).isSameOrBefore(date) &&
    dayjs(event.to_date).isSameOrAfter(date)
  )
    return {
      leave: event.leave,
      leave_type: event.leave_type,
    };
};

const handleShifts = (
  event: ShiftAssignment,
  date: Dayjs,
  mappedEvents: MappedEvents,
  employee: string,
  key: string,
) => {
  if (
    dayjs(event.start_date).isSameOrBefore(date) &&
    (dayjs(event.end_date).isSameOrAfter(date) || !event.end_date)
  ) {
    if (!Array.isArray(mappedEvents[employee][key]))
      mappedEvents[employee][key] = [];
    mappedEvents[employee][key].push({
      name: event.name,
      shift_type: event.shift_type,
      shift_location: event.shift_location,
      status: event.status,
      start_time: dayjs(event.start_time, "hh:mm:ss").format("HH:mm"),
      end_time: dayjs(event.end_time, "hh:mm:ss").format("HH:mm"),
      color: event.color.toLowerCase() as Color,
      custom_project_name: event.custom_project_name,
      custom_project: event.custom_project,
      custom_project_designation: event.custom_project_designation,
      note: event.note,
    });
  }
};

const sortShiftsByStartTime = (
  mappedEvents: MappedEvents,
  employee: string,
  key: string,
) => {
  if (Array.isArray(mappedEvents[employee][key]))
    mappedEvents[employee][key].sort((a: Shift, b: Shift) =>
      a.start_time.localeCompare(b.start_time),
    );
};
const profileEmployee = ref<{ name: string; label: string } | null>(null);
</script>

<style>
th,
td {
  @apply max-w-36 min-w-36;
  font-size: 0.875rem;
}

th:first-child,
td:first-child {
  @apply sticky left-0 max-w-64 min-w-64 bg-white border-r;
}

.blocked-cell {
  @apply text-sm text-gray-500 text-center p-2;
}
</style>
