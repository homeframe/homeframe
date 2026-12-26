/**
 * The words for the built-in widgets' select choices (#326).
 *
 * A select's `options` stay the values the config stores ('left', 'cover');
 * `optionLabels` beside them gives each value the English the settings form
 * shows and the catalog id that says it in the screen's language, the same
 * pair a field's `label`/`labelKey` is. `widgetWords(field, 'options')` in
 * contract.js reads them.
 */

const WORDS = {
  // Alignment (header)
  left: { label: 'Left', labelKey: 'widget.option.left' },
  center: { label: 'Center', labelKey: 'widget.option.center' },
  right: { label: 'Right', labelKey: 'widget.option.right' },
  // Orientation (divider)
  horizontal: { label: 'Horizontal', labelKey: 'widget.option.horizontal' },
  vertical: { label: 'Vertical', labelKey: 'widget.option.vertical' },
  // Image fit (image, picture elements)
  cover: { label: 'Fill (crop the edges)', labelKey: 'widget.option.cover' },
  contain: { label: 'Fit (show all of it)', labelKey: 'widget.option.contain' },
  fill: { label: 'Stretch', labelKey: 'widget.option.fill' },
  // Tabs style
  pills: { label: 'Pills', labelKey: 'widget.option.pills' },
  underline: { label: 'Underline', labelKey: 'widget.option.underline' },
  // Weather forecast
  daily: { label: 'Daily', labelKey: 'widget.option.daily' },
  hourly: { label: 'Hourly', labelKey: 'widget.option.hourly' },
  none: { label: 'None', labelKey: 'widget.option.none' },
  // Graph statistic and style
  auto: { label: 'Automatic', labelKey: 'widget.option.auto' },
  mean: { label: 'Average', labelKey: 'widget.option.mean' },
  min: { label: 'Lowest', labelKey: 'widget.option.min' },
  max: { label: 'Highest', labelKey: 'widget.option.max' },
  change: { label: 'Change', labelKey: 'widget.option.change' },
  line: { label: 'Line', labelKey: 'widget.option.line' },
  bars: { label: 'Bars', labelKey: 'widget.option.bars' },
  // Calendar view
  agenda: { label: 'Agenda', labelKey: 'widget.option.agenda' },
  day: { label: 'Day', labelKey: 'widget.option.day' },
  week: { label: 'Week', labelKey: 'widget.option.week' },
  month: { label: 'Month', labelKey: 'widget.option.month' },
  people: { label: 'Side by side', labelKey: 'widget.option.people' },
  // Status strip categories
  locks: { label: 'Unlocked locks', labelKey: 'widget.option.locks' },
  doors: { label: 'Open doors', labelKey: 'widget.option.doors' },
  media: { label: 'Media playing', labelKey: 'widget.option.media' },
  lights: { label: 'Lights on', labelKey: 'widget.option.lights' },
  covers: { label: 'Open blinds', labelKey: 'widget.option.covers' },
  fans: { label: 'Fans on', labelKey: 'widget.option.fans' },
  climate: { label: 'Heating or cooling', labelKey: 'widget.option.climate' },
};

/**
 * The `optionLabels` for a select whose `options` are these values.
 * @param {string[]} values
 * @returns {Record<string, { label: string, labelKey: string }>}
 */
export function optionLabels(values) {
  return Object.fromEntries(values.filter((value) => WORDS[value]).map((value) => [value, WORDS[value]]));
}
