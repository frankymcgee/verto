<template>
  <div>
    <Combobox
      size="sm"
      v-model="value"
      :options="displayOptions"
      :label="props.label"
      :filterable="false"
      :class="disabled ? 'pointer-events-none' : ''"
      :disabled="disabled"
      @update:query="handleQueryUpdate"
    />
  </div>
</template>

<script setup>
import { createResource, Combobox, debounce } from "frappe-ui";
import { ref, computed, watch } from "vue";

const props = defineProps({
  doctype: {
    type: String,
    required: true,
  },
  modelValue: {
    type: String,
    required: false,
    default: "",
  },
  filters: {
    type: Object,
    default: () => ({}),
  },
  disabled: {
    type: Boolean,
    default: false,
  },
  titleOnly: Boolean,
  selectedLabel: String,
  label: {
    type: String,
    default: "",
  },
});

const emit = defineEmits(["update:modelValue"]);

const selectedOption = ref(null);
const searchText = ref("");

const value = computed({
  get: () => props.modelValue,
  set: (val) => {
    const newVal =
      val && typeof val === "object" && val.value !== undefined
        ? val.value
        : val;
    emit("update:modelValue", newVal || "");
  },
});

const options = createResource({
  url: "frappe.desk.search.search_link",
  params: {
    doctype: props.doctype,
    txt: searchText.value,
    filters: props.filters,
  },
  method: "POST",
  transform: (data) => {
    return data.map((doc) => {
      const title = doc.description?.split(",")[0].trim();
      return {
        label: props.titleOnly ? (doc.label || doc.value) : (title && title !== doc.value ? `${title} : ${doc.value}` : doc.value),
        value: doc.value,
      };
    });
  },
});

// Search results can change after a selection. Keep its label available while
// editing the query or waiting for the next response.
watch(
  [() => props.modelValue, () => options.data],
  ([selected, results]) => {
    if (selectedOption.value?.value !== selected) {
      selectedOption.value = results?.find((item) => item.value === selected) ?? null;
    }
  },
  { immediate: true },
);

const displayOptions = computed(() => {
  const results = options.data || [];
  const selected = selectedOption.value?.value === props.modelValue
    ? selectedOption.value
    : props.modelValue && props.selectedLabel
      ? { label: props.selectedLabel, value: props.modelValue }
      : null;
  if (!selected) return results;

  if (results.some((item) => item.value === selected.value)) {
    return results.map((item) => item.value === selected.value ? selected : item);
  }
  return [...results, { ...selected, disabled: true }];
});

const reloadOptions = (searchTextVal) => {
  options.update({
    params: {
      txt: searchTextVal,
      doctype: props.doctype,
      filters: props.filters,
    },
  });
  options.reload();
};

const handleQueryUpdate = debounce((newQuery) => {
  const val = newQuery || "";

  if (props.modelValue && (!val || val === props.modelValue || val === selectedOption.value?.label)) return;

  if (searchText.value === val) return;
  searchText.value = val;
  reloadOptions(val);
}, 300);

watch(
  () => [props.doctype, props.filters, props.disabled],
  () => {
    if (!props.doctype || props.disabled) return;
    searchText.value = "";
    reloadOptions("");
  },
  { immediate: true, deep: true },
);
</script>
