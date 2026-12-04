export const ENVIRONMENT_OPTIONS = [
  { value: 'all', label: 'All' },
  { value: 'local', label: 'Local' },
  { value: 'cloud', label: 'Cloud Simulation' },
  { value: 'dc', label: 'Data Center' },
];

export const ENVIRONMENT_LABELS = Object.fromEntries(
  ENVIRONMENT_OPTIONS
    .filter((option) => option.value !== 'all')
    .map(({ value, label }) => [value, label]),
);

export function filterByEnvironment(items, environment) {
  if (environment === 'all') return items;
  return items.filter((item) => item.environment === environment);
}
