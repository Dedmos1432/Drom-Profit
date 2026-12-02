import { useId, useLayoutEffect, useMemo, useRef } from 'react';
import type { KeyboardEvent, MouseEvent } from 'react';
import full from '../../../../assets/body/Body-Full.svg?raw';
import mini from '../../../../assets/body/Body-Mini-Camry.svg?raw';
import type { Part } from '@/entities/comparison/contract';
import { bodyStatus, formatNumber, partNames } from '@/entities/comparison/presentation';
import styles from './BodyDiagram.module.css';

type PartId = Part['part_id'];
const fills = {
  unchecked: 'var(--dp-color-palette-soft-gray)',
  original: 'var(--dp-color-palette-green-soft)',
  painted: 'var(--dp-color-palette-warning-soft)',
  replaced: 'var(--dp-color-palette-blue-soft)',
  repair: 'var(--dp-color-palette-red-soft)',
};
const edges = {
  unchecked: '#617386',
  original: 'var(--dp-color-palette-green)',
  painted: 'var(--dp-color-palette-amber)',
  replaced: 'var(--dp-color-palette-blue-strong)',
  repair: 'var(--dp-color-palette-red)',
};
// Anchors and available label widths in the original 216 × 428 viewBox.
const paintLabels = {
  'front-bumper': [108, 27, 86],
  hood: [108, 82, 86],
  'front-left-fender': [30, 103, 23, 74],
  'front-right-fender': [186, 103, 23, 74],
  'front-left-door': [34, 183, 25, 68],
  'front-right-door': [182, 183, 25, 68],
  'rear-left-door': [32, 247, 25, 58],
  'rear-right-door': [184, 247, 25, 58],
  roof: [108, 224, 76],
  'rear-left-fender': [31, 325, 22, 53],
  'rear-right-fender': [185, 325, 22, 53],
  'trunk-lid': [108, 344, 78],
  'rear-bumper': [108, 396, 84],
} satisfies Record<PartId, [number, number, number, number?]>;

export function namespaceSvg(svg: Element, prefix: string) {
  const ids = new Map<string, string>();
  let next = 0;
  for (const element of [svg, ...svg.querySelectorAll('[id]')]) {
    const id = element.getAttribute('id');
    if (!id) continue;
    const updated = prefix + '-' + ++next;
    if (!ids.has(id)) ids.set(id, updated);
    element.setAttribute('id', updated);
  }

  for (const element of [svg, ...svg.querySelectorAll('*')]) {
    for (const attribute of Array.from(element.attributes)) {
      let value = attribute.value.replace(
        /url\(\s*['"]?#([^)'"]+)['"]?\s*\)/g,
        (original, id: string) => {
          const updated = ids.get(id.trim());
          return updated ? 'url(#' + updated + ')' : original;
        },
      );
      if (attribute.localName === 'href' && value.startsWith('#')) {
        const updated = ids.get(value.slice(1));
        if (updated) value = '#' + updated;
      }
      attribute.value = value;
    }
  }
}

function markup(prefix: string, compact: boolean) {
  const svg = new DOMParser().parseFromString(
    compact ? mini : full,
    'image/svg+xml',
  ).documentElement;
  namespaceSvg(svg, prefix);
  if (!compact) svg.querySelector('text')?.parentElement?.remove();
  return new XMLSerializer().serializeToString(svg);
}

function addFeedback(group: Element, outline: Element) {
  if (group.querySelector('[data-part-feedback]')) return;
  for (const kind of ['halo', 'selection', 'focus']) {
    const path = outline.cloneNode(false) as Element;
    path.removeAttribute('id');
    path.setAttribute('fill', 'none');
    path.setAttribute('aria-hidden', 'true');
    path.setAttribute('data-part-feedback', kind);
    group.append(path);
  }
}

function addPaintLabel(layer: Element, part: PartId, value: number) {
  const [x, y, width, vertical] = paintLabels[part] as [number, number, number, number?];
  const label = layer.ownerDocument.createElementNS(layer.namespaceURI, 'text') as SVGTextElement;
  label.setAttribute('x', String(x));
  label.setAttribute('y', String(y));
  label.setAttribute('text-anchor', 'middle');
  label.setAttribute('dominant-baseline', 'central');
  label.setAttribute('class', styles.coat ?? '');
  label.textContent = formatNumber(value);
  layer.append(label);
  const naturalWidth = label.getComputedTextLength?.() ?? label.textContent.length * 7;
  if (vertical && naturalWidth > width) {
    label.setAttribute('transform', `rotate(-90 ${x} ${y})`);
  }
  const available = vertical && naturalWidth > width ? vertical : width;
  if (naturalWidth > available) {
    label.setAttribute('textLength', String(available));
    label.setAttribute('lengthAdjust', 'spacingAndGlyphs');
  }
}

function update(
  svg: Element,
  parts: Part[],
  selected: PartId | undefined,
  interactive: boolean,
  compact: boolean,
) {
  svg.querySelector('[data-paint-labels]')?.remove();
  const labels = svg.ownerDocument.createElementNS(svg.namespaceURI, 'g');
  labels.setAttribute('data-paint-labels', '');
  if (!interactive) svg.setAttribute('aria-hidden', 'true');
  else {
    svg.setAttribute('role', 'group');
    svg.setAttribute('aria-label', 'Детали кузова');
    svg.append(labels);
  }
  for (const part of parts) {
    const group = svg.querySelector(`[data-part-id="${part.part_id}"]`);
    if (!group) continue;
    const color = part.repair_required ? 'repair' : part.status;
    group.setAttribute('data-state', color);
    group.setAttribute('data-selected', String(part.part_id === selected));
    group.querySelector('use[fill]')?.setAttribute('fill', fills[color]);
    const outline = group.querySelector('path[stroke]:not([data-part-feedback])');
    outline?.setAttribute('stroke', edges[color]);
    if (interactive) {
      if (outline) addFeedback(group, outline);
      group.setAttribute('tabindex', '0');
      group.setAttribute('role', 'button');
      group.setAttribute('aria-pressed', String(part.part_id === selected));
      const coat =
        part.paint_thickness_um === null
          ? ''
          : ', ' + formatNumber(part.paint_thickness_um) + ' мкм';
      group.setAttribute(
        'aria-label',
        partNames[part.part_id] +
          ', ' +
          bodyStatus[part.status] +
          (part.repair_required ? ', требуется ремонт' : '') +
          coat,
      );
      if (part.paint_thickness_um !== null && !compact) {
        addPaintLabel(labels, part.part_id, part.paint_thickness_um);
      }
    }
  }
}

export function BodyDiagram({
  parts,
  selected,
  compact = false,
  onSelect,
}: {
  parts: Part[];
  selected?: PartId;
  compact?: boolean;
  onSelect?: (id: PartId) => void;
}) {
  const id = useId().replace(/[^A-Za-z0-9_-]/g, '-');
  const diagram = useRef<HTMLSpanElement>(null);
  const interactive = !!onSelect;
  const content = useMemo(() => ({ __html: markup('body' + id, compact) }), [id, compact]);
  useLayoutEffect(() => {
    const svg = diagram.current?.firstElementChild;
    if (svg) update(svg, parts, selected, interactive, compact);
  }, [parts, selected, interactive, compact, content]);

  function select(event: MouseEvent<HTMLSpanElement> | KeyboardEvent<HTMLSpanElement>) {
    if ('key' in event && event.key !== 'Enter' && event.key !== ' ') return;
    if (!(event.target instanceof Element)) return;
    const part = event.target.closest('[data-part-id]')?.getAttribute('data-part-id') as
      PartId | undefined;
    if (part && onSelect) {
      event.preventDefault();
      onSelect(part);
    }
  }

  return (
    <span
      ref={diagram}
      className={interactive ? styles.interactive : styles.static}
      onClick={interactive ? select : undefined}
      onKeyDown={interactive ? select : undefined}
      dangerouslySetInnerHTML={content}
    />
  );
}
