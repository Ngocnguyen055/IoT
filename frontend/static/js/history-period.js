const MIN_YEAR = 1970;
const MAX_YEAR = 9999;
const YEARS_PER_PAGE = 12;
const PICKER_STEPS = {week: 1, month: 12, year: 12 * YEARS_PER_PAGE};
const shortDate = new Intl.DateTimeFormat('vi-VN', {day: '2-digit', month: '2-digit'});
const fullDate = new Intl.DateTimeFormat('vi-VN', {day: '2-digit', month: '2-digit', year: 'numeric'});

const localDate = value => new Date(`${value}T00:00:00`);
const inputDate = date => new Date(date.getTime() - date.getTimezoneOffset() * 60_000).toISOString().slice(0, 10);
const addDays = (date, days) => new Date(date.getFullYear(), date.getMonth(), date.getDate() + days);
const monday = date => addDays(date, -((date.getDay() + 6) % 7));
const yearPage = year => MIN_YEAR + Math.floor((year - MIN_YEAR) / YEARS_PER_PAGE) * YEARS_PER_PAGE;

function weekLabel(date) {
  const start = monday(date), end = addDays(start, 6);
  const formatStart = start.getFullYear() === end.getFullYear() ? shortDate : fullDate;
  return `${formatStart.format(start)} – ${fullDate.format(end)}`;
}

export function calendarRange(period, date) {
  if (!period) return {};
  let start = localDate(date);
  if (period === 'week') start = monday(start);
  if (period === 'month') start.setDate(1);
  if (period === 'year') start.setMonth(0, 1);
  const end = new Date(start);
  if (period === 'year') end.setFullYear(end.getFullYear() + 1);
  else if (period === 'month') end.setMonth(end.getMonth() + 1);
  else end.setDate(end.getDate() + (period === 'week' ? 7 : 1));
  return {since: Math.max(0, start.getTime() / 1000), until: end.getTime() / 1000};
}

export function createHistoryPeriodPicker(root, dateInput) {
  const element = id => root.getElementById(id);
  const picker = element('historyPeriodPicker');
  if (!picker) return () => {};
  const trigger = element('historyPeriodButton');
  const popup = element('historyPeriodOptions');
  const heading = element('historyPickerHeading');
  const previous = element('historyPickerPrevious');
  const next = element('historyPickerNext');
  const choices = element('historyPeriodChoices');
  let period = '', displayedMonth;

  function labelFor(date) {
    if (period === 'week') return weekLabel(date);
    if (period === 'month') return `Tháng ${date.getMonth() + 1}/${date.getFullYear()}`;
    return `Năm ${date.getFullYear()}`;
  }

  function choice(date, text, selected) {
    const button = root.createElement('button');
    button.type = 'button';
    button.textContent = text;
    button.ariaLabel = period === 'week' ? `Tuần ${labelFor(date)}` : labelFor(date);
    button.ariaPressed = String(selected);
    button.addEventListener('click', () => {
      dateInput.value = inputDate(date.getFullYear() < MIN_YEAR ? new Date(MIN_YEAR, 0, 1) : date);
      trigger.textContent = labelFor(localDate(dateInput.value));
      popup.hidePopover?.();
      trigger.focus();
      render();
    });
    return button;
  }

  function addWeeks(monthStart, selected) {
    const names = root.createElement('div');
    names.className = 'history-week-days';
    for (const name of ['T2', 'T3', 'T4', 'T5', 'T6', 'T7', 'CN']) {
      const day = root.createElement('span');
      day.textContent = name;
      names.append(day);
    }
    choices.append(names);
    const month = monthStart.getMonth();
    const monthEnd = new Date(monthStart.getFullYear(), month + 1, 0);
    const selectedWeek = monday(selected).getTime();
    for (let start = monday(monthStart); start <= monthEnd; start = addDays(start, 7)) {
      const button = choice(start, '', start.getTime() === selectedWeek);
      button.className = 'history-week-choice';
      for (let offset = 0; offset < 7; offset++) {
        const day = root.createElement('span');
        const date = addDays(start, offset);
        day.textContent = date.getDate();
        if (date.getMonth() !== month) day.className = 'history-week-outside';
        button.append(day);
      }
      choices.append(button);
    }
  }

  function shiftedMonth(direction) {
    return new Date(displayedMonth.getFullYear(), displayedMonth.getMonth() + direction * PICKER_STEPS[period], 1);
  }

  function render() {
    const selected = localDate(dateInput.value);
    const year = displayedMonth.getFullYear(), month = displayedMonth.getMonth();
    const firstYear = yearPage(year), lastYear = Math.min(MAX_YEAR, firstYear + YEARS_PER_PAGE - 1);
    const unit = {week: 'tháng', month: 'năm', year: 'nhóm năm'}[period];
    previous.ariaLabel = `Xem ${unit} trước`;
    next.ariaLabel = `Xem ${unit} sau`;
    previous.disabled = shiftedMonth(-1).getFullYear() < MIN_YEAR;
    next.disabled = shiftedMonth(1).getFullYear() > MAX_YEAR;
    choices.replaceChildren();
    choices.className = period === 'week' ? 'history-week-list' : 'history-period-grid';
    if (period === 'week') {
      heading.textContent = `Tháng ${month + 1}/${year}`;
      addWeeks(displayedMonth, selected);
    } else if (period === 'month') {
      heading.textContent = `Năm ${year}`;
      for (let index = 0; index < 12; index++) {
        choices.append(choice(new Date(year, index, 1), `Tháng ${index + 1}`,
          year === selected.getFullYear() && index === selected.getMonth()));
      }
    } else {
      heading.textContent = `${firstYear} – ${lastYear}`;
      for (let value = firstYear; value <= lastYear; value++) {
        choices.append(choice(new Date(value, 0, 1), String(value), value === selected.getFullYear()));
      }
    }
  }

  for (const [button, direction] of [[previous, -1], [next, 1]]) {
    button.addEventListener('click', () => {
      displayedMonth = shiftedMonth(direction);
      render();
    });
  }
  popup.addEventListener('beforetoggle', event => {
    if (event.newState !== 'open') return;
    const bounds = trigger.getBoundingClientRect();
    const {clientWidth, clientHeight} = root.documentElement;
    const below = clientHeight - bounds.bottom - 12, above = bounds.top - 12;
    const openAbove = below < 280 && above > below;
    popup.style.left = `${Math.max(12, Math.min(bounds.left, clientWidth - 300))}px`;
    popup.style.top = openAbove ? 'auto' : `${bounds.bottom + 6}px`;
    popup.style.bottom = openAbove ? `${clientHeight - bounds.top + 6}px` : 'auto';
    popup.style.maxHeight = `${(openAbove ? above : below) - 6}px`;
  });

  return function update(mode, busy) {
    const changed = period !== mode;
    period = mode;
    picker.hidden = !PICKER_STEPS[mode];
    trigger.disabled = busy;
    if (picker.hidden || busy) popup.hidePopover?.();
    if (picker.hidden) return;
    const selected = localDate(dateInput.value);
    trigger.textContent = labelFor(selected);
    if (changed) {
      const year = selected.getFullYear();
      displayedMonth = mode === 'year' ? new Date(yearPage(year), 0, 1) : new Date(year, selected.getMonth(), 1);
      render();
    }
  };
}
