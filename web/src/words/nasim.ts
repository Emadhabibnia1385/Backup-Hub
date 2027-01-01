/**
 * The words Nasim shows by itself, in English. Nasim has them in Persian only, so vite.config.ts
 * lays these over its own. Parts the panel does not use (bank cards, phones, files) are left out.
 */
const common = {
  back: 'Back', cancel: 'Cancel', clearSearch: 'Clear search', close: 'Close', closeDialog: 'Close window', confirm: 'Confirm',
  copied: 'Copied', copy: 'Copy', copyFailed: 'Not copied', copyFailedHint: 'The text is selected; copy it by hand.',
  copyFailedByHand: 'Not copied; select the value and copy it by hand.', copyOf: (label: string) => `Copy ${label}`,
  loading: 'Loading', retry: 'Try again', selectPlaceholder: 'Choose',
};
const validation = {
  required: 'Fill in this field.', requiredMark: 'required', choose: 'Choose one.', check: 'Tick this to go on.',
  tooShort: (count: string) => `Write at least ${count} characters.`, tooLong: (count: string) => `Write at most ${count} characters.`,
  email: 'This email address is not valid.', url: 'This web address is not valid; start with https://.',
  pattern: 'This value has the wrong format.', min: (value: string) => `It cannot be less than ${value}.`,
  max: (value: string) => `It cannot be more than ${value}.`, invalid: 'This value is not valid.',
};
const state = {
  errorTitle: 'Could not load', errorMessage: 'Check your connection and try again.', contactSupport: 'Contact support',
  trackingCode: 'Tracking code', retryIn: (seconds: string) => `Try again (${seconds} seconds)`, emptyTable: 'Nothing to show.',
  noResultsTitle: 'No matches', noResults: 'Change the search or the filters.', clearFilters: 'Clear filters',
  refreshFailed: 'Could not refresh', staleRows: 'You are seeing the last data that arrived.',
  offline: 'You are offline. The data refreshes once you are connected again.',
};
export const toast = { close: common.close, loading: common.loading, region: 'Notifications' };
export const base = { common, toast: { region: toast.region }, validation, state };

/** React Aria speaks English by itself; only what Nasim reads from this table on its own is here. */
export const reactAria = {
  '@react-aria/numberfield': {
    decrease: (args: { fieldLabel: string }) => `Decrease ${args.fieldLabel}`,
    increase: (args: { fieldLabel: string }) => `Increase ${args.fieldLabel}`,
    numberField: 'Number field',
  },
};

export const words = {
  confirm: {
    reason: 'Reason', reasonOptional: 'Reason (optional)', reasonAtLeast: (count: string) => `Write at least ${count} characters.`,
    typeToConfirm: (phrase: string) => `To confirm, type “${phrase}”`,
  },
  formDialog: {
    discardTitle: 'Discard unsaved changes?', discardDescription: 'What you entered in this form will be lost.',
    discard: 'Discard changes', keepEditing: 'Keep editing',
  },
  secret: {
    stored: 'Stored', willClear: 'Cleared when you save', replace: 'Replace', clear: 'Clear', undoClear: 'Undo',
    show: 'Show value', hide: 'Hide value',
  },
  usageBar: { warning: 'Near the limit', danger: 'At the limit', unlimited: 'Unlimited' },
  shell: {
    openMenu: 'Open menu', closeMenu: 'Close menu', collapseSidebar: 'Collapse sidebar', expandSidebar: 'Expand sidebar',
    badge: (count: string) => `${count} waiting`, filterNav: 'Find a page', noNavMatch: 'No page has this name.',
    moreActions: 'More actions', linkAway: 'to another site', linkNewTab: 'in a new tab',
  },
  pager: {
    label: 'Pages', previous: 'Previous page', next: 'Next page', page: (page: string) => `Page ${page}`,
    pageOf: (page: string, total: string) => `Page ${page} of ${total}`, refreshing: 'Refreshing', loadMore: 'Show more',
    loadedMore: (count: string) => `${count} more shown`,
  },
  table: {
    selectAll: 'Select all', selectRow: 'Select row', details: 'Details',
    summary: (from: string, to: string, total: string) => `${from} to ${to} of ${total}`, pageSize: 'Rows per page',
    pageChosen: (count: string) => `All ${count} on this page are selected.`, chooseAllMatching: (total: string) => `Select all ${total}`,
    allChosen: (total: string) => `All ${total} are selected.`, clearSelection: 'Clear selection',
    selectionCap: (max: string) => `At most ${max} can be selected together.`, edit: (label: string) => `Edit ${label}`,
    saving: 'Saving', saveFailed: 'Not saved. Try again.', editHint: 'Enter to save, Esc to cancel', groupCount: (count: string) => `${count} items`,
  },
  toolbar: {
    all: 'All', clearFacet: (name: string) => `Clear ${name}`, moreSelected: (first: string, others: string) => `${first} and ${others} more`,
    sort: 'Sort', sortDirection: 'Sort direction', ascending: 'Ascending', descending: 'Descending', refresh: 'Refresh',
    refreshing: 'Refreshing', autoRefresh: 'Auto refresh', autoRefreshOff: 'Off', everySeconds: (seconds: string) => `Every ${seconds} seconds`,
    columns: 'Columns', filters: 'Filters', filtersChosen: (label: string, count: string) => `${label}, ${count} selected`,
    clearAll: 'Clear all', chosenFilters: 'Selected filters', removeFilter: (name: string) => `Remove filter ${name}`,
    autoRefreshNamed: (every: string, isPaused: boolean) => `Auto refresh: ${every}${isPaused ? ', paused' : ''}`,
    pause: 'Pause', resume: 'Resume', refreshed: 'Refreshed', refreshFailed: 'Could not refresh',
    lastUpdated: (when: string) => `Last refreshed ${when}`, justNow: 'a moment ago', showResults: (count: string) => `Show ${count} results`,
    noResults: 'No results', rangeFrom: 'From', rangeTo: 'To', rangeBetween: (from: string, to: string) => `${from} to ${to}`,
    rangeAtLeast: (from: string) => `From ${from}`, rangeAtMost: (to: string) => `To ${to}`,
  },
  actionBar: { label: 'Bulk actions', clear: 'Clear selection' },
  rowActions: { more: 'More actions' },
  listPage: {
    label: 'List', toolbar: (label: string) => `Tools for ${label}`, search: (label: string) => `Search ${label.toLowerCase()}`,
    tabs: 'Status', chosen: (count: string) => `${count} selected`, rowActions: 'Actions',
  },
  tabs: {
    scrollStart: 'Scroll tabs left', scrollEnd: 'Scroll tabs right', scrollUp: 'Scroll tabs up', scrollDown: 'Scroll tabs down',
  },
  multiSelect: { placeholder: 'Search and choose', remove: 'Remove', selected: 'Selected', clear: 'Clear all', noResults: 'Nothing found.' },
  breadcrumbs: { label: 'Breadcrumbs', folded: 'Pages in between' },
  stepper: { position: (step: string, total: string, name: string) => `Step ${step} of ${total}: ${name}` },
  linkList: { empty: 'Nothing to show.', loading: 'Loading' },
  wizard: { next: 'Continue', back: 'Back', finish: 'Confirm and finish' },
  saveBar: {
    save: 'Save changes', discard: 'Discard', changes: (count: string) => `${count} unsaved ${count === '1' ? 'change' : 'changes'}`,
    unsaved: 'Unsaved changes', failed: 'Not saved. Try again.',
  },
  leave: {
    title: 'Leave this page without saving?', description: 'Your unsaved changes will be lost.',
    leave: 'Leave without saving', stay: 'Stay on page',
  },
  settings: {
    saving: 'Saving…', saved: 'Saved', failed: 'Not saved; the previous value is back.', retry: 'Try again',
    turnOn: 'Turn on', turnOff: 'Turn off',
  },
};

/** In place: Nasim's other modules already hold these objects. */
export function lay(target: object, over: object) {
  const into = target as Record<string, unknown>;
  for (const [key, value] of Object.entries(over)) {
    if (!(key in into)) throw new Error(`Nasim has no word «${key}» any more`);
    if (typeof value === 'object' && value !== null) lay(into[key] as object, value as object);
    else into[key] = value;
  }
}
