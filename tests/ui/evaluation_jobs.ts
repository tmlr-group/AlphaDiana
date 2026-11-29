import {always, eventually} from '@antithesishq/bombadil';
import {actions, extract, registerCustomAction} from '@antithesishq/bombadil/browser';
import {isVisible} from '@antithesishq/bombadil/browser/dom';

const jobs = ['fixture-one', 'fixture-two'];

function cancelRow(document: Document): Element | undefined {
  return [...document.querySelectorAll('tr[data-row-key]')]
    .find((row) => row.querySelector('td')?.textContent === 'fixture-cancel');
}

function confirmation(document: Document, window: Window): HTMLButtonElement | undefined {
  return [...document.querySelectorAll<HTMLButtonElement>('.ant-popconfirm button')]
    .find((button) => button.textContent?.trim() === 'OK' && isVisible(window, button));
}

const view = extract(({document, window}) => {
  const title = [...document.querySelectorAll('.ant-drawer-title')]
    .find((element) => element.textContent?.startsWith('Logs: '));
  const drawer = title?.closest('.ant-drawer');
  const logBox = drawer?.querySelector('pre');
  const lines = [...(drawer?.querySelectorAll('pre > div') ?? [])]
    .map((line) => [...line.childNodes]
      .filter((node) => node.nodeType === 3)
      .map((node) => node.textContent)
      .join(''));
  return {
    title: title?.textContent?.trim() ?? '',
    log: lines.join('\n').trim(),
    rows: [...document.querySelectorAll('tr[data-row-key]')]
      .map((row) => row.getAttribute('data-row-key')),
    shown: !!logBox && logBox.getBoundingClientRect().top < window.innerHeight - 40,
    canCancel: cancelRow(document)?.querySelector('.ant-tag')?.textContent === 'RUNNING',
    confirmation: !!confirmation(document, window),
    cancelled: cancelRow(document)?.querySelector('.ant-tag')?.textContent === 'CANCELLED',
  };
}).named('jobView');

const openLog = registerCustomAction('openJobLog', async (document, _window, id: string) => {
  const row = [...document.querySelectorAll('tr[data-row-key]')]
    .find((element) => element.getAttribute('data-row-key') === id);
  const button = [...(row?.querySelectorAll('button') ?? [])]
    .find((element) => element.textContent?.trim() === 'Logs');
  if (!button) throw new Error(`Missing Logs button for ${id}`);
  button.click();
});

const closeLog = registerCustomAction('closeJobLog', async (document, window) => {
  const button = [...document.querySelectorAll<HTMLButtonElement>('button[aria-label="Close"]')]
    .find((element) => isVisible(window, element));
  if (!button) throw new Error('Missing visible Close button');
  button.click();
});

const cancel = registerCustomAction('cancelJob', async (document) => {
  const button = [...(cancelRow(document)?.querySelectorAll('button') ?? [])]
    .find((element) => element.textContent?.trim() === 'Cancel');
  if (!button) throw new Error('Missing Cancel button for the submitted job');
  button.click();
});

const confirm = registerCustomAction('confirmCancellation', async (document, window) => {
  const button = confirmation(document, window);
  if (!button) throw new Error('Missing visible cancellation confirmation');
  button.click();
});

export const explore = actions(() => {
  const {rows, title, log, shown, canCancel, confirmation} = view.current;
  if (title) return log && shown ? [closeLog(), 'Reload'] : ['Wait'];
  if (confirmation) return [confirm()];
  if (jobs.every((id) => rows.includes(id))) {
    return [...jobs.map((id) => openLog(id)), 'Reload', ...(canCancel ? [cancel()] : [])];
  }
  return ['Wait'];
});

export const logBelongsToSelectedJob = always(() => {
  const {title, log, shown} = view.current;
  if (!log || !shown) return true;
  return jobs.some((id) => title === `Logs: ${id}` && log === `Recorded output for ${id}`);
});

export const firstJobIsReachable = eventually(
  () => view.current.log === 'Recorded output for fixture-one',
).within(25, 'seconds');
export const secondJobIsReachable = eventually(
  () => view.current.log === 'Recorded output for fixture-two',
).within(25, 'seconds');
export const cancellationIsReachable = eventually(
  () => view.current.cancelled,
).within(25, 'seconds');
