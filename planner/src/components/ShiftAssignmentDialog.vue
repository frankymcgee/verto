<template>
  <Dialog
    :open="dialogOpen"
    :title="dialog.title"
    size="5xl"
    @update:open="
      (open) => {
        if (!open) {
          closeDialog();
        }
      }
    "
  >
    <div
      class="planner-shift-assignment-dialog-body overflow-visible px-6 py-5"
    >
      <div class="grid grid-cols-1 sm:grid-cols-2 gap-6">
        <div class="min-w-0">
          <Combobox
            label="Employee"
            v-model="form.employee"
            :options="employeeOptions"
            :class="selectedEmployeeTextColor"
          >
            <template #item-label="{ item }">
              <span class="truncate" :class="employeeTextColor(item.value)">{{ item.label }}</span>
            </template>
          </Combobox>
        </div>
        <FormControl
          type="text"
          label="Company"
          v-model="form.company"
          :disabled="true"
        />

        <FormControl
          type="text"
          label="Employee Name"
          v-model="form.employee_name"
          :disabled="true"
        />
        <FormControl
          type="text"
          label="Department"
          v-model="form.department"
          :disabled="true"
        />

        <div class="min-w-0">
          <Combobox
            label="Project"
            v-model="form.custom_project"
            :options="[
              { label: `Select Project`, value: '' },
              ...projectOptions.map((option) => ({
                label: `${option.label}`,
                value: option.value,
              })),
            ]"
          />
        </div>

        <div class="min-w-0">
          <Select
            label="Shift Type"
            v-model="form.shift_type"
            :options="shiftTypeOptions"
          />
        </div>

        <div class="min-w-0">
          <Combobox
            label="Project Designation"
            v-model="form.custom_project_designation"
            :disabled="!getId(form.custom_project)"
            :options="designationOptions"
          />
        </div>

        <FormControl
          type="date"
          format="YYYY-MM-DD"
          label="Start Date"
          v-model="form.start_date"
        />
        <FormControl
          type="date"
          format="YYYY-MM-DD"
          label="End Date"
          v-model="form.end_date"
        />

        <div class="min-w-0">
          <Combobox
            label="Shift Location"
            v-model="form.shift_location"
            :options="[
              { label: `Select Shift Location`, value: '' },
              ...shiftLocationOptions.map((location) => ({
                label: `${location}`,
                value: location,
              })),
            ]"
          />
        </div>

        <section class="space-y-2 rounded border border-outline-gray-2 p-3 text-sm sm:col-span-2"
          aria-label="Mobilisation readiness">
          <div class="flex flex-wrap items-center gap-2">
            <h4 class="font-medium">Mobilisation readiness</h4>
            <span v-if="getId(form.employee)" class="rounded-full px-2 py-1 text-xs-medium"
              :class="statusColor(selectedReadiness?.status)">
              {{ selectedReadiness?.status || 'Not assessed' }}
            </span>
            <Button v-if="readinessError" size="sm" @click="retryReadiness++">Retry</Button>
            <label v-if="checkedCandidates" class="flex items-center gap-2">
              <Checkbox v-model="readyOnly" />
              Ready only
            </label>
          </div>
          <p v-if="!readinessScope" class="text-ink-gray-6">Select a project and enter a start and end date to check readiness.</p>
          <p v-else-if="checkingCandidates" role="status">Checking readiness…</p>
          <p v-if="readinessError" role="status">Some readiness checks could not be completed. Check your access or retry.</p>
          <p v-if="selectedReadiness?.inactive" class="text-ink-gray-6">Employee inactive</p>
          <ul v-if="selectedReadiness?.requirements.length" class="max-h-48 divide-y overflow-y-auto">
            <li v-for="item in selectedReadiness.requirements" :key="item.name" class="py-1.5">
              <strong>{{ item.credential }}</strong>
              <span class="ml-2 rounded-full px-2 py-1 text-xs-medium"
                :class="statusColor(item.status)">{{ item.status }}</span>
              <div class="text-xs text-ink-gray-6">
                {{ item.kind }} · {{ item.site || 'Customer-wide' }}<span v-if="item.expiry_date"> · Expires {{ item.expiry_date }}</span>
              </div>
            </li>
          </ul>
        </section>

        <div class="min-w-0">
          <Select
            label="Status"
            v-model="form.status"
            :options="[
              { label: `Active`, value: 'Active' },
              { label: `Inactive`, value: 'Inactive' },
            ]"
          />
        </div>

        <FormControl type="textarea" label="Note" v-model="form.note" />

        <div
          v-if="!props.shiftAssignmentName && showShiftScheduleSettings"
          class="space-y-3"
        >
          <div class="min-w-0">
            <Select
              label="Schedule Type"
              v-model="scheduleType"
              :disabled="!!form.shift_schedule_assignment"
              :options="[
                ...scheduleTypeOptions.map((option) => ({
                  label: `${option}`,
                  value: option,
                })),
              ]"
            />
          </div>

          <label
            v-if="isRollingScheduleType"
            class="flex items-start gap-2 rounded-4 border bg-gray-50 px-3 py-2 text-sm text-gray-700"
          >
            <Checkbox v-model="includeFlyInFlyOut" />
            <span>
              <span class="block font-medium text-gray-800"
                >Add fly in / fly out</span
              >
              <span class="block text-xs text-gray-500">
                Creates FI on the first day and FO on the last day of each
                swing.
              </span>
            </span>
          </label>
        </div>
      </div>

      <p v-if="props.shiftAssignmentName" class="mt-4 text-xs text-gray-600">
        Updates apply to this entire Shift Assignment.
        <template v-if="form.shift_schedule_assignment">
          Other assignments in the recurring schedule keep their current settings.
        </template>
      </p>

      <div
        v-if="
          (!props.shiftAssignmentName && showShiftScheduleSettings) ||
          form.shift_schedule_assignment
        "
        class="mt-6 space-y-6"
      >
        <hr />
        <h4 class="font-semibold">Schedule Settings</h4>
        <div
          :class="
            scheduleType === 'Rolling Day/Night Roster'
              ? 'grid grid-cols-3 gap-6'
              : 'grid grid-cols-1 sm:grid-cols-2 gap-6'
          "
        >
          <div v-if="scheduleType === 'Repeat On Days'" class="min-w-0">
            <Select
              label="Frequency"
              v-model="frequency"
              :disabled="!!props.shiftAssignmentName"
              :options="[
                { label: `Every Week`, value: 'Every Week' },
                { label: `Every 2 Weeks`, value: 'Every 2 Weeks' },
                { label: `Every 3 Weeks`, value: 'Every 3 Weeks' },
                { label: `Every 4 Weeks`, value: 'Every 4 Weeks' },
              ]"
            />
          </div>

          <FormControl
            v-if="scheduleType === 'Rolling Roster'"
            type="number"
            label="Days On Site"
            v-model="rollingRoster.days_on_site"
            :disabled="!!props.shiftAssignmentName"
          />

          <FormControl
            v-if="scheduleType === 'Rolling Roster'"
            type="number"
            label="Days Off Site"
            v-model="rollingRoster.days_off_site"
            :disabled="!!props.shiftAssignmentName"
          />

          <FormControl
            v-if="scheduleType === 'Rolling Day/Night Roster'"
            type="number"
            label="Days On Site DS"
            v-model="rollingDayNightRoster.days_on_site_ds"
            :disabled="!!props.shiftAssignmentName"
          />

          <FormControl
            v-if="scheduleType === 'Rolling Day/Night Roster'"
            type="number"
            label="Days On Site NS"
            v-model="rollingDayNightRoster.days_on_site_ns"
            :disabled="!!props.shiftAssignmentName"
          />

          <FormControl
            v-if="scheduleType === 'Rolling Day/Night Roster'"
            type="number"
            label="Days Off Site"
            v-model="rollingDayNightRoster.days_off_site"
            :disabled="!!props.shiftAssignmentName"
          />

          <FormControl
            v-if="scheduleType === 'Dynamic Rolling Roster'"
            type="number"
            label="Number of Rolling Rosters"
            v-model="dynamicRollingRoster.swing_count"
            :disabled="!!props.shiftAssignmentName"
          />

          <div
            v-if="scheduleType === 'Dynamic Rolling Roster'"
            class="col-span-2 space-y-3"
          >
            <div
              v-for="(swing, index) in visibleDynamicRollingSwings"
              :key="index"
              class="rounded-4 border bg-white p-3"
            >
              <div class="mb-3 text-sm-medium text-gray-700">
                Swing {{ index + 1 }}
              </div>
              <div class="grid grid-cols-1 sm:grid-cols-2 gap-6">
                <FormControl
                  type="number"
                  :label="`Swing ${index + 1} Days On Site`"
                  v-model="swing.days_on_site"
                  :disabled="!!props.shiftAssignmentName"
                />
                <FormControl
                  type="number"
                  :label="`Swing ${index + 1} Days Off Site`"
                  v-model="swing.days_off_site"
                  :disabled="!!props.shiftAssignmentName"
                />
              </div>
            </div>
          </div>

          <div v-if="scheduleType === 'Repeat On Days'" class="space-y-1.5">
            <div class="text-xs text-gray-600">Repeat On Days</div>
            <div
              class="border rounded-4 grid grid-flow-col h-7 justify-stretch overflow-clip"
            >
              <Checkbox v-for="(_, day) of repeatOnDays" :key="day" :label="day.substring(0, 3)" v-model="repeatOnDays[day]" :disabled="!!props.shiftAssignmentName" class="px-2" />
            </div>
          </div>

          <div
            v-if="isRollingScheduleType"
            :class="
              scheduleType === 'Rolling Day/Night Roster'
                ? 'col-span-3'
                : 'col-span-2'
            "
            class="rounded-4 border bg-gray-50 px-3 py-2 text-xs text-gray-600"
          >
            <template
              v-if="scheduleType === 'Rolling Roster' && includeFlyInFlyOut"
            >
              Rolling roster will create each swing using <b>FI</b> on the first
              day, the selected Shift Type for the days in between, and
              <b>FO</b> on the final day.
            </template>
            <template v-else-if="scheduleType === 'Rolling Roster'">
              Rolling roster will create each on-site swing using the selected
              Shift Type only. FI and FO shifts will not be created.
            </template>
            <template
              v-else-if="
                scheduleType === 'Rolling Day/Night Roster' &&
                includeFlyInFlyOut
              "
            >
              Rolling Day/Night roster will create <b>FI</b> on the first day,
              then <b>DS</b>, then <b>NS</b>, and <b>FO</b> on the final day of
              each swing.
            </template>
            <template v-else-if="scheduleType === 'Rolling Day/Night Roster'">
              Rolling Day/Night roster will create each swing using
              <b>DS</b> for the day-shift block and <b>NS</b> for the
              night-shift block. FI and FO shifts will not be created.
            </template>
            <template v-else-if="includeFlyInFlyOut">
              Dynamic rolling roster will cycle through each configured swing
              pattern. Each swing will create <b>FI</b> on the first day, the
              selected Shift Type for the days in between, and <b>FO</b> on the
              final day.
            </template>
            <template v-else>
              Dynamic rolling roster will cycle through each configured swing
              pattern and create each on-site day using the selected Shift Type
              only. FI and FO shifts will not be created.
            </template>
          </div>
        </div>
      </div>
    </div>
    <template #actions
      ><div class="border-t border-gray-200 bg-gray-50 px-6 py-4">
        <div class="flex space-x-3 justify-end">
          <Button size="md" variant="subtle" class="w-28" @click="closeDialog">
            Cancel
          </Button>
          <Dropdown
            v-if="props.shiftAssignmentName"
            :options="
              actions.map((option) => ({
                label: option.label,
                onClick: () => runDeleteOption(option),
              }))
            "
            :button="{
              label: 'Delete',
              theme: 'red',
              variant: 'outline',
              size: 'md',
            }"
          />
          <Button
            size="md"
            variant="solid"
            :disabled="dialog.actionDisabled"
            :loading="!!props.shiftAssignmentName && (updateShift.loading || shiftAssignment?.get?.loading)"
            class="w-28"
            @click="dialog.action"
          >
            {{ dialog.button }}
          </Button>
        </div>
      </div></template
    >
  </Dialog>
  <Dialog
    :open="dialogOpen && showDeleteDialog"
    :title="deleteDialogOptions.title"
    size="md"
    @update:open="
      (open) => {
        if (!open) {
          showDeleteDialog = false;
        }
      }
    "
  >
    <div class="px-5 py-4 text-sm text-gray-700">
      <div v-html="deleteDialogOptions.message" />
    </div>
    <template #actions
      ><div
        class="flex justify-end gap-2 border-t border-gray-200 bg-gray-50 px-5 py-4"
      >
        <Button variant="subtle" @click="showDeleteDialog = false"
          >Cancel</Button
        >
        <Button variant="solid" @click="confirmDelete">Confirm</Button>
      </div></template
    >
  </Dialog>
</template>

<script setup lang="ts">
import { Checkbox } from "frappe-ui";
import Dialog from "./PlannerDialog.vue";
import { statusColor } from "../utils/credentialStatus";
import { checkRosterReadiness, type Readiness } from "../utils/rosterReadiness";
import { Dropdown } from "frappe-ui";
import { Combobox, Select } from "frappe-ui";
import { reactive, ref, computed, watch } from "vue";
import { usePlannerBootstrap } from "../utils/bootstrap";
import {
  FormControl,
  Button,
  createDocumentResource,
  createResource,
  createListResource,
} from "frappe-ui";
import { dayjs, raiseToast } from "../utils";
import type { ProjectShiftAssignmentDefaults } from "../types/shiftAssignment";

type Status = "Active" | "Inactive";

type Selectish = string | { value: string; label?: string };
type Form = {
  [
    K in
      | "company"
      | "employee_name"
      | "department"
      | "employee"
      | "shift_type"
      | "shift_location"
      | "note"
      | "custom_project"
      | "custom_project_designation"
  ]: Selectish;
} & {
  start_date: string;
  end_date: string;
  status: Status | { value: Status; label?: Status };
  shift_schedule_assignment?: string;
};

interface Props {
  modelValue?: boolean;
  isDialogOpen: boolean;
  shiftAssignmentName?: string;
  assignmentDefaults?: ProjectShiftAssignmentDefaults | null;
  selectedCell?: { employee: string; date: string };
  employees?: { name: string; employee_name: string }[] | null;
}

const props = withDefaults(defineProps<Props>(), { employees: () => [] });
const emit = defineEmits<{
  (e: "update:modelValue", value: boolean): void;
  (e: "fetchEvents"): void;
}>();

const formObject: Form = {
  employee: "",
  company: "",
  employee_name: "",
  department: "",
  shift_type: "",
  start_date: "",
  shift_location: "",
  note: "",
  end_date: "",
  status: "Active",
  shift_schedule_assignment: "",
  custom_project: "",
  custom_project_designation: "",
};

const repeatOnDaysObject = {
  Monday: false,
  Tuesday: false,
  Wednesday: false,
  Thursday: false,
  Friday: false,
  Saturday: false,
  Sunday: false,
};

const form = reactive({ ...formObject });
const repeatOnDays = reactive({ ...repeatOnDaysObject });
const editableFields = [
  "employee", "shift_type", "start_date", "end_date", "shift_location",
  "custom_project", "custom_project_designation", "status", "note",
] as const;

const shiftAssignment = ref<any>();
const selectedDate = ref<string>();
const frequency = ref("Every Week");
type ScheduleType =
  | "Repeat On Days"
  | "Rolling Roster"
  | "Rolling Day/Night Roster"
  | "Dynamic Rolling Roster";
const scheduleTypeOptions: ScheduleType[] = [
  "Repeat On Days",
  "Rolling Roster",
  "Rolling Day/Night Roster",
  "Dynamic Rolling Roster",
];
const scheduleType = ref<ScheduleType>("Repeat On Days");
const includeFlyInFlyOut = ref(true);
const rollingRoster = reactive({ days_on_site: 8, days_off_site: 6 });
const rollingDayNightRoster = reactive({
  days_on_site_ds: 8,
  days_on_site_ns: 8,
  days_off_site: 12,
});
const dynamicRollingRoster = reactive({
  swing_count: 2,
  swings: [
    { days_on_site: 8, days_off_site: 6 },
    { days_on_site: 4, days_off_site: 3 },
  ],
});
const isRollingScheduleType = computed(
  () =>
    scheduleType.value === "Rolling Roster" ||
    scheduleType.value === "Rolling Day/Night Roster" ||
    scheduleType.value === "Dynamic Rolling Roster",
);
const visibleDynamicRollingSwings = computed(() => {
  const count = Math.max(
    1,
    Math.min(20, Number(dynamicRollingRoster.swing_count) || 1),
  );
  return dynamicRollingRoster.swings.slice(0, count);
});
const showDeleteDialog = ref(false);
const showDeleteMenu = ref(false);
const deleteDialogOptions = ref<{
  title: string;
  message: string;
  action: () => void;
}>({
  title: "",
  message: "",
  action: () => {},
});

const dialogOpen = computed({
  get: () => props.modelValue ?? props.isDialogOpen,
  set: (value: boolean) => emit("update:modelValue", value),
});

const closeDialog = () => {
  dialogOpen.value = false;
  showDeleteDialog.value = false;
  showDeleteMenu.value = false;
};

const confirmDelete = () => {
  const action = deleteDialogOptions.value.action;
  showDeleteDialog.value = false;
  showDeleteMenu.value = false;
  action();
};

const runDeleteOption = (option: { onClick?: () => void }) => {
  showDeleteMenu.value = false;
  option.onClick?.();
};

const dialog = computed(() => {
  if (props.shiftAssignmentName) {
    return {
      title: `[${selectedDate.value}] Shift Assignment ${props.shiftAssignmentName}`,
      button: "Update",
      action: updateShiftAssigment,
      actionDisabled: !shiftAssignment.value?.doc || shiftAssignment.value?.get?.loading || updateShift.loading || employee.loading ||
        Object.keys(changedValues.value).length === 0,
    };
  }
  return {
    title: "New Shift Assignment",
    button: "Submit",
    action: createShiftAssigment,
    actionDisabled: false,
  };
});

const actions = computed(() => {
  const options: any[] = [
    {
      label: `Shift for ${selectedDate.value}`,
      onClick: () => {
        deleteDialogOptions.value = {
          title: "Delete Shift?",
          message: `This will remove Shift Assignment: <a href='/desk/shift-assignment/${props.shiftAssignmentName}' target='_blank'><u>${props.shiftAssignmentName}</u></a> scheduled for <b>${selectedDate.value}</b>.`,
          action: () => deleteCurrentShift.submit(),
        };
        showDeleteDialog.value = true;
      },
    },
    {
      label: "All Consecutive Shifts",
      onClick: () => {
        deleteDialogOptions.value = {
          title: "Delete Shift Assignment?",
          message: `This will delete Shift Assignment: <a href='/desk/shift-assignment/${props.shiftAssignmentName}' target='_blank'><u>${props.shiftAssignmentName}</u></a> (scheduled from <b>${form.start_date}</b>${form.end_date ? ` to <b>${form.end_date}</b>` : ""}).`,
          action: async () => {
            await shiftAssignment.value.setValue.submit({ docstatus: 2 });
            shiftAssignments.delete.submit(props.shiftAssignmentName as string);
          },
        };
        showDeleteDialog.value = true;
      },
    },
  ];
  if (form.shift_schedule_assignment)
    options.push({
      label: "Shift Schedule Assignment",
      onClick: () => {
        deleteDialogOptions.value = {
          title: "Delete Shift Schedule Assignment?",
          message: `This will delete Shift Schedule Assignment: <a href='/desk/shift-schedule-assignment/${form.shift_schedule_assignment}' target='_blank'><u>${form.shift_schedule_assignment}</u></a> and all the shifts associated with it.`,
          action: () => deleteShiftScheduleAssignment.submit(),
        };
        showDeleteDialog.value = true;
      },
    });
  return options;
});

const showShiftScheduleSettings = computed(() => {
  if (
    !form.start_date ||
    dayjs(form.end_date).diff(dayjs(form.start_date), "d") < 7
  ) {
    frequency.value = "Every Week";
    if (!props.shiftAssignmentName) scheduleType.value = "Repeat On Days";
    return false;
  }
  return true;
});

const employees = computed(() => {
  const options = (props.employees ?? []).map((e) => ({
    label: `${e.name}: ${e.employee_name}`,
    value: e.name,
    employee_name: e.employee_name,
  }));
  const saved = shiftAssignment.value?.doc;
  if (saved?.employee && !options.some((option) => option.value === saved.employee)) {
    options.unshift({
      label: `${saved.employee}: ${saved.employee_name || saved.employee}`,
      value: saved.employee,
      employee_name: saved.employee_name || saved.employee,
    });
  }
  return options;
});

// --- Utils
const getId = (val: Selectish) =>
  val && typeof val === "object" ? (val as any).value : (val as string) || "";
const changedValues = computed(() => Object.fromEntries(
  editableFields
    .filter((field) => getId(form[field]) !== (shiftAssignment.value?.doc?.[field] || ""))
    .map((field) => [field, getId(form[field])]),
));

const readinessByEmployee = ref<Record<string, Readiness>>({});
const checkingCandidates = ref(false);
const checkedCandidates = ref(false);
const readyOnly = ref(false);
const readinessError = ref(false);
const retryReadiness = ref(0);

const readinessScope = computed(() => {
  const project = getId(form.custom_project);
  const { start_date, end_date } = form;
  if (!dialogOpen.value || !project || !start_date || !end_date || end_date < start_date) return null;
  return { project, site: getId(form.shift_location), start_date, end_date };
});
const selectedEmployee = computed(() => getId(form.employee));
const selectedReadiness = computed(() => readinessByEmployee.value[selectedEmployee.value]);
const employeeReadinessStatus = (employee: string) =>
  readinessByEmployee.value[employee]?.status || (employee && checkedCandidates.value ? "Not assessed" : "");

const employeeTextClasses: Record<string, [string, string]> = {
  "Ready": ["text-ink-green-7", "[&_input]:text-ink-green-7"],
  "Action pending": ["text-ink-amber-8", "[&_input]:text-ink-amber-8"],
  "Requirements unmet": ["text-ink-red-7", "[&_input]:text-ink-red-7"],
  "Not assessed": ["text-ink-gray-6", "[&_input]:text-ink-gray-6"],
};
const employeeTextColor = (employee: string) => employeeTextClasses[employeeReadinessStatus(employee)]?.[0];
const selectedEmployeeTextColor = computed(() => employeeTextClasses[employeeReadinessStatus(selectedEmployee.value)]?.[1]);

const employeeOptions = computed(() => [
  { label: "Select Employee", value: "" },
  ...employees.value.flatMap(({ label, value }) => {
    const readiness = readinessByEmployee.value[value];
    if (readyOnly.value && readiness?.status !== "Ready" && value !== selectedEmployee.value) return [];
    const status = employeeReadinessStatus(value);
    return [{ label: status ? `${label} · ${status}` : label, value }];
  }),
]);

watch([readinessScope, employees, retryReadiness], async ([scope, options], _, onCleanup) => {
  let current = true;
  onCleanup(() => { current = false; });
  readinessByEmployee.value = {};
  checkingCandidates.value = Boolean(scope);
  checkedCandidates.value = false;
  readinessError.value = false;
  readyOnly.value = false;
  if (!scope) return;
  try {
    await checkRosterReadiness(
      scope,
      options.map(({ value }) => value),
      (result) => Object.assign(readinessByEmployee.value, result),
      () => current,
    );
    if (current) checkedCandidates.value = true;
  } catch {
    if (current) readinessError.value = true;
  } finally {
    if (current) checkingCandidates.value = false;
  }
});

// --- Watchers
watch(
  () => dialogOpen.value,
  (val) => {
    if (!val) return;
    showDeleteDialog.value = false;

    if (props.shiftAssignmentName) {
      Object.assign(form, formObject);
      shiftAssignment.value = getShiftAssignment(props.shiftAssignmentName);
      if (props.selectedCell) selectedDate.value = props.selectedCell.date;
    } else {
      Object.assign(form, formObject);
      selectedDate.value = undefined;
      shiftAssignment.value = undefined;
      scheduleType.value = "Repeat On Days";
      frequency.value = "Every Week";
      includeFlyInFlyOut.value = true;
      rollingRoster.days_on_site = 8;
      rollingRoster.days_off_site = 6;
      rollingDayNightRoster.days_on_site_ds = 8;
      rollingDayNightRoster.days_on_site_ns = 8;
      rollingDayNightRoster.days_off_site = 12;
      dynamicRollingRoster.swing_count = 2;
      dynamicRollingRoster.swings.splice(
        0,
        dynamicRollingRoster.swings.length,
        { days_on_site: 8, days_off_site: 6 },
        { days_on_site: 4, days_off_site: 3 },
      );
      Object.assign(repeatOnDays, repeatOnDaysObject);
      if (props.assignmentDefaults) {
        form.custom_project = props.assignmentDefaults.custom_project;
        form.custom_project_designation = props.assignmentDefaults.custom_project_designation || "";
        form.shift_location = props.assignmentDefaults.shift_location;
        form.shift_type = props.assignmentDefaults.shift_type;
        form.start_date = props.assignmentDefaults.start_date || "";
        form.end_date = props.assignmentDefaults.end_date || "";
      } else if (props.selectedCell) {
        form.employee = props.selectedCell.employee;
        form.start_date = props.selectedCell.date;
        form.end_date = props.selectedCell.date;
      }
    }
  },
);

watch(
  () => form.employee,
  (val) => {
    const saved = shiftAssignment.value?.doc;
    if (props.shiftAssignmentName && getId(val) === saved?.employee) {
      form.employee_name = saved.employee_name || "";
      form.company = saved.company || "";
      form.department = saved.department || "";
      return;
    }
    if (val) employee.fetch();
    else {
      form.employee_name = "";
      form.company = "";
      form.department = "";
    }
  },
);

watch(
  () => form.start_date,
  () => {
    Object.assign(repeatOnDays, repeatOnDaysObject);
    if (!form.start_date) return;
    const day = dayjs(form.start_date).format("dddd");
    repeatOnDays[day as keyof typeof repeatOnDays] = true;
  },
  { immediate: true },
);

watch(
  () => dynamicRollingRoster.swing_count,
  () => {
    let count = Number(dynamicRollingRoster.swing_count) || 1;
    count = Math.max(1, Math.min(20, Math.floor(count)));
    dynamicRollingRoster.swing_count = count;

    while (dynamicRollingRoster.swings.length < count) {
      dynamicRollingRoster.swings.push({ days_on_site: 8, days_off_site: 6 });
    }

    if (dynamicRollingRoster.swings.length > count) {
      dynamicRollingRoster.swings.splice(count);
    }
  },
);

// --- Actions
const updateShiftAssigment = () => {
  // The resource's onError displays validation and revision errors.
  void updateShift.submit().catch(() => {});
};

const createShiftAssigment = () => {
  if (
    showShiftScheduleSettings.value &&
    scheduleType.value === "Rolling Roster"
  ) {
    createRollingRosterAssignment.submit();
    return;
  }

  if (
    showShiftScheduleSettings.value &&
    scheduleType.value === "Rolling Day/Night Roster"
  ) {
    createRollingDayNightRosterAssignment.submit();
    return;
  }

  if (
    showShiftScheduleSettings.value &&
    scheduleType.value === "Dynamic Rolling Roster"
  ) {
    createDynamicRollingRosterAssignment.submit();
    return;
  }

  if (
    showShiftScheduleSettings.value &&
    (Object.values(repeatOnDays).some((day) => !day) ||
      frequency.value !== "Every Week")
  ) {
    createShiftAssignmentSchedule.submit();
  } else {
    insertShift.submit();
  }
};

// --- Resources
const updateShift = createResource({
  url: "verto.api.planner_shift.update",
  makeParams: () => ({
    name: props.shiftAssignmentName,
    expected_modified: shiftAssignment.value?.doc?.modified,
    values: changedValues.value,
  }),
  onSuccess() {
    raiseToast("success", "Shift Assignment updated successfully!");
    emit("fetchEvents");
    void shiftAssignment.value.reload().catch(() => {});
  },
  onError(error: { messages?: string[]; message?: string }) {
    raiseToast("error", error.messages?.[0] || error.message || "Could not update Shift Assignment.");
  },
});

const getShiftAssignment = (name: string) =>
  createDocumentResource({
    doctype: "Shift Assignment",
    name,
    onSuccess: (data: Record<string, any>) => {
      Object.keys(form).forEach((k) => {
        // copy known fields if present on doc
        if (k in data) (form as any)[k] = data[k];
      });
      // native selects use plain string values
      form.employee = data.employee || "";
      form.shift_type = data.shift_type || "";
      form.shift_location = data.shift_location || "";
      form.custom_project = data.custom_project || "";
      form.custom_project_designation = data.custom_project_designation || "";
      form.status = data.status || "Active";
      if (form.shift_schedule_assignment) shiftSchedule.fetch();
    },
    onError(error: { messages: string[] }) {
      raiseToast("error", error.messages[0]);
    },
    setValue: {
      onSuccess() {
        raiseToast("success", "Shift Assignment updated successfully!");
        emit("fetchEvents");
      },
      onError(error: { messages: string[] }) {
        raiseToast("error", error.messages[0]);
      },
    },
  });

const employee = createResource({
  url: "verto.api.planner.get_values",
  makeParams() {
    const employee = getId(form.employee);
    return {
      doctype: "Employee",
      name: employee,
      fields: ["name", "employee_name", "company", "department"],
    };
  },
  onSuccess: (d: {
    name: string;
    employee_name: string;
    company: string;
    department: string;
  }) => {
    if (d.name !== getId(form.employee)) return;
    form.employee_name = d.employee_name;
    form.company = d.company;
    form.department = d.department;
  },
  onError(error: { messages: string[] }) {
    raiseToast("error", error.messages[0]);
  },
});

const shiftSchedule = createResource({
  url: "verto.api.planner.get_schedule_from_assignment",
  makeParams: () => ({
    shift_schedule_assignment: form.shift_schedule_assignment,
  }),
  onSuccess: (d: { frequency: string; repeat_on_days: string[] }) => {
    frequency.value = d.frequency;
    for (const day in repeatOnDays) {
      repeatOnDays[day as keyof typeof repeatOnDays] =
        d.repeat_on_days.includes(day);
    }
  },
  onError(error: { messages: string[] }) {
    raiseToast("error", error.messages[0]);
  },
});

const bootstrap = usePlannerBootstrap();
const designationOptions = computed(() => {
  const names: string[] = (bootstrap.data?.references?.designation || []).map((row: { name: string }) => row.name);
  const selected = getId(form.custom_project_designation);
  if (selected && !names.includes(selected)) names.unshift(selected);
  return [{ label: "Unspecified designation", value: "" }, ...names.map((name) => ({ label: name, value: name }))];
});
watch(() => getId(form.custom_project), (project) => {
  if (!project) form.custom_project_designation = "";
});
const shiftTypes = computed<{ name: string; custom_planner_active?: number | string }[]>(
  () => bootstrap.data?.references?.shift_type || [],
);
const inactiveShiftTypes = computed(() => new Set(
  shiftTypes.value.filter((row) => String(row.custom_planner_active) === "0").map((row) => row.name),
));
const shiftTypeOptions = computed(() => {
  const options = shiftTypes.value
    .filter(({ name }) => !inactiveShiftTypes.value.has(name))
    .map(({ name }) => ({ label: name, value: name, disabled: false }));
  const saved = shiftAssignment.value?.doc?.shift_type;
  const selected = getId(form.shift_type);
  if (selected && !options.some(({ value }) => value === selected)) {
    const inactive = inactiveShiftTypes.value.has(selected);
    if (!inactive || selected === saved) {
      options.unshift({ label: inactive ? `${selected} (inactive)` : selected, value: selected, disabled: inactive });
    }
  }
  return [{ label: "Select Shift Type", value: "", disabled: false }, ...options];
});
watch([inactiveShiftTypes, () => getId(form.shift_type)], ([inactive, selected]) => {
  if (inactive.has(selected) && selected !== shiftAssignment.value?.doc?.shift_type) {
    form.shift_type = "";
  }
});
const shiftLocations = computed(() => ({ data: (bootstrap.data?.references?.shift_location || []).map((row: { name: string }) => row.name) }));

const shiftLocationOptions = computed(() => {
  const locations: string[] = shiftLocations.value.data;
  const selected = getId(form.shift_location);
  return selected && !locations.includes(selected)
    ? [selected, ...locations]
    : locations;
});

// Projects: Open only, show more than 20
const projectOptions = computed(() => {
  const options = (bootstrap.data?.projects || []).map((p: any) => ({
    label: p.project_name || p.name,
    value: p.name, // send ID
  }));
  const defaults = props.assignmentDefaults;
  const saved = shiftAssignment.value?.doc;
  if (saved?.custom_project && !options.some((option: { value: string }) => option.value === saved.custom_project)) {
    options.unshift({ value: saved.custom_project, label: saved.custom_project_name || saved.custom_project });
  }
  // The source project can be outside the first page or no longer be Open.
  if (
    defaults?.custom_project &&
    !options.some(
      (option: { value: string }) => option.value === defaults.custom_project,
    )
  ) {
    options.unshift({
      value: defaults.custom_project,
      label: defaults.project_name || defaults.custom_project,
    });
  }
  return options;
});

const shiftAssignments = createListResource({
  doctype: "Shift Assignment",
  insert: {
    onSuccess() {
      raiseToast("success", "Shift Assignment created successfully!");
      emit("fetchEvents");
    },
    onError(error: { messages: string[] }) {
      raiseToast("error", error.messages[0]);
    },
  },
  delete: {
    onSuccess() {
      raiseToast("success", "Shift Assignment deleted successfully!");
      emit("fetchEvents");
    },
    onError(error: { messages: string[] }) {
      raiseToast("error", error.messages[0]);
    },
  },
});

const insertShift = createResource({
  url: "verto.api.planner.insert_shift",
  makeParams() {
    return {
      employee: getId(form.employee),
      shift_type: getId(form.shift_type),
      shift_location: getId(form.shift_location),
      company: form.company,
      status: form.status,
      start_date: form.start_date,
      end_date: form.end_date,
      note: form.note,
      custom_project: getId(form.custom_project),
      custom_project_designation: getId(form.custom_project_designation),
    };
  },
  onSuccess: () => {
    raiseToast("success", "Shift Assignment created successfully!");
    emit("fetchEvents");
  },
  onError(error: { messages: string[] }) {
    raiseToast("error", error.messages[0]);
  },
});

const deleteCurrentShift = createResource({
  url: "verto.api.planner.break_shift",
  makeParams: () => ({
    assignment: props.shiftAssignmentName,
    date: selectedDate.value,
  }),
  onSuccess: () => {
    raiseToast("success", "Shift deleted successfully!");
    emit("fetchEvents");
  },
  onError(error: { messages: string[] }) {
    raiseToast("error", error.messages[0]);
  },
});

const createShiftAssignmentSchedule = createResource({
  url: "verto.api.planner.create_shift_schedule_assignment",
  makeParams() {
    return {
      employee: getId(form.employee),
      shift_type: getId(form.shift_type),
      company: form.company,
      status: form.status,
      start_date: form.start_date,
      end_date: form.end_date,
      note: form.note,
      shift_location: getId(form.shift_location),
      repeat_on_days: Object.keys(repeatOnDays).filter(
        (d) => repeatOnDays[d as keyof typeof repeatOnDays],
      ),
      frequency: frequency.value,
      custom_project: getId(form.custom_project),
      custom_project_designation: getId(form.custom_project_designation),
    };
  },
  onSuccess: () => {
    raiseToast("success", "Shift Schedule Assignment created successfully!");
    emit("fetchEvents");
  },
  onError(error: { messages: string[] }) {
    raiseToast("error", error.messages[0]);
  },
});

const createRollingRosterAssignment = createResource({
  url: "verto.api.planner.create_rolling_roster_assignment",
  makeParams() {
    return {
      employee: getId(form.employee),
      shift_type: getId(form.shift_type),
      company: form.company,
      status: form.status,
      start_date: form.start_date,
      end_date: form.end_date,
      note: form.note,
      shift_location: getId(form.shift_location),
      custom_project: getId(form.custom_project),
      custom_project_designation: getId(form.custom_project_designation),
      days_on_site: rollingRoster.days_on_site,
      days_off_site: rollingRoster.days_off_site,
      include_fly_in_out: includeFlyInFlyOut.value,
    };
  },
  onSuccess: () => {
    raiseToast("success", "Rolling Roster created successfully!");
    emit("fetchEvents");
  },
  onError(error: { messages: string[] }) {
    raiseToast("error", error.messages[0]);
  },
});

const createRollingDayNightRosterAssignment = createResource({
  url: "verto.api.planner.create_rolling_day_night_roster_assignment",
  makeParams() {
    return {
      employee: getId(form.employee),
      company: form.company,
      status: form.status,
      start_date: form.start_date,
      end_date: form.end_date,
      note: form.note,
      shift_location: getId(form.shift_location),
      custom_project: getId(form.custom_project),
      custom_project_designation: getId(form.custom_project_designation),
      days_on_site_ds: rollingDayNightRoster.days_on_site_ds,
      days_on_site_ns: rollingDayNightRoster.days_on_site_ns,
      days_off_site: rollingDayNightRoster.days_off_site,
      include_fly_in_out: includeFlyInFlyOut.value,
      day_shift_type: "DS",
      night_shift_type: "NS",
    };
  },
  onSuccess: () => {
    raiseToast("success", "Rolling Day/Night Roster created successfully!");
    emit("fetchEvents");
  },
  onError(error: { messages: string[] }) {
    raiseToast("error", error.messages[0]);
  },
});

const createDynamicRollingRosterAssignment = createResource({
  url: "verto.api.planner.create_dynamic_rolling_roster_assignment",
  makeParams() {
    return {
      employee: getId(form.employee),
      shift_type: getId(form.shift_type),
      company: form.company,
      status: form.status,
      start_date: form.start_date,
      end_date: form.end_date,
      note: form.note,
      shift_location: getId(form.shift_location),
      custom_project: getId(form.custom_project),
      custom_project_designation: getId(form.custom_project_designation),
      roster_segments: visibleDynamicRollingSwings.value.map((swing) => ({
        days_on_site: swing.days_on_site,
        days_off_site: swing.days_off_site,
      })),
      include_fly_in_out: includeFlyInFlyOut.value,
    };
  },
  onSuccess: () => {
    raiseToast("success", "Dynamic Rolling Roster created successfully!");
    emit("fetchEvents");
  },
  onError(error: { messages: string[] }) {
    raiseToast("error", error.messages[0]);
  },
});

const deleteShiftScheduleAssignment = createResource({
  url: "verto.api.planner.delete_shift_schedule_assignment",
  makeParams: () => ({
    shift_schedule_assignment: form.shift_schedule_assignment,
  }),
  onSuccess: () => {
    raiseToast("success", "Shift Schedule Assignment deleted successfully!");
    emit("fetchEvents");
  },
  onError(error: { messages: string[] }) {
    raiseToast("error", error.messages[0]);
  },
});
</script>
