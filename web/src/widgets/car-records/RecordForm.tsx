import { useEffect, useRef, useState } from 'react';
import { Controller, useForm, useWatch } from 'react-hook-form';
import { ZodError } from 'zod';
import { Button, Checkbox, Input, Radio, Select, Textarea } from '@/shared/ui';
import type { Command } from '@/entities/comparison/contract';
import type { Draft, FormSpec } from './forms';
import styles from './Records.module.css';
import colors from './BodyDiagram.module.css';

export function RecordForm({
  spec,
  busy,
  awaitingConfirmation = false,
  onDirty,
  onSave,
  onCancel,
  leading,
  focus = true,
  focusField,
  reveal = false,
}: {
  spec: FormSpec;
  busy: boolean;
  awaitingConfirmation?: boolean;
  onDirty: (dirty: boolean) => void;
  onSave: (command: Command) => void;
  onCancel: () => void;
  leading?: React.ReactNode;
  focus?: boolean;
  focusField?: string;
  reveal?: boolean;
}) {
  const {
    control,
    getValues,
    setValue,
    reset,
    formState: { isDirty },
  } = useForm<Draft>({ defaultValues: spec.defaults });
  const values = useWatch({ control }) as Draft;
  const container = useRef<HTMLFormElement>(null);
  const [submitted, setSubmitted] = useState(false);
  const [touched, setTouched] = useState(false);
  useEffect(() => {
    onDirty(isDirty);
    return () => onDirty(false);
  }, [isDirty, onDirty]);
  useEffect(() => {
    if (focus)
      queueMicrotask(() => {
        const form = container.current;
        const selected = focusField
          ? form?.querySelector<HTMLElement>(`[name="${focusField}"]`)
          : undefined;
        const control = selected ?? form?.querySelector<HTMLElement>('input, textarea, select');
        control?.focus({ preventScroll: true });
        if (reveal) (selected ?? form)?.scrollIntoView?.({ block: 'nearest' });
      });
  }, [focus, focusField, reveal]);

  function evaluate(draft: Draft) {
    try {
      return { command: spec.command(draft), issues: undefined };
    } catch (error) {
      if (!(error instanceof ZodError)) throw error;
      return {
        command: undefined,
        issues: Object.fromEntries(
          error.issues.map((v) => [String(v.path[0] ?? 'form'), v.message]),
        ),
      };
    }
  }

  const { command, issues } = evaluate(values);
  const description = spec.description?.(values);
  const summary = spec.summary?.(values);
  const showError = submitted || touched;
  return (
    <form
      ref={container}
      noValidate
      className={spec.inline ? styles.plainForm : styles.form}
      onSubmit={(event) => {
        event.preventDefault();
        setSubmitted(true);
        const ready = evaluate(getValues()).command;
        if (ready && !busy && !awaitingConfirmation) onSave(ready);
      }}
    >
      {!spec.inline && <h3 className={styles.formTitle}>{spec.title}</h3>}
      <fieldset disabled={busy || awaitingConfirmation} className={styles.fields}>
        {leading}
        {description && <p className={styles.muted}>{description}</p>}
        {spec.controls(values).map((definition) => {
          const { name, kind, label, options, placeholder, maxLength } = definition;
          if (kind === 'body-states') {
            const status = values.status;
            const work = values.work_kind;
            return (
              <fieldset key={name} className={styles.choices}>
                <legend>Состояние детали</legend>
                <p className={styles.bodyChoiceHint}>{label}</p>
                <div className={styles.bodyChoices}>
                  {options?.map(([option, caption]) => {
                    const isWork = option === 'repair' || option === 'replace';
                    const standalone = option === 'unchecked' || option === 'original';
                    const historical = status === 'painted' || status === 'replaced';
                    const checked = isWork ? work === option : status === option && (!standalone || !work);
                    return (
                      <div key={option} data-state={option} className={colors.choice}>
                        <Checkbox
                          label={caption}
                          name="status"
                          checked={checked}
                          disabled={!checked && (standalone ? Boolean(work) || historical
                            : isWork ? Boolean(work) : historical)}
                          onChange={() => {
                            const nextStatus = isWork ? (status === 'unchecked' ? 'original' : status)
                              : checked && !standalone ? 'original' : option;
                            const nextWork = standalone ? '' : isWork ? (checked ? '' : option) : work;
                            if (typeof nextStatus === 'string') setValue('status', nextStatus, { shouldDirty: true });
                            if (typeof nextWork === 'string') setValue('work_kind', nextWork, { shouldDirty: true });
                          }}
                        />
                      </div>
                    );
                  })}
                </div>
              </fieldset>
            );
          }
          return (
            <Controller
              key={name}
              name={name}
              control={control}
              render={({ field }) => {
                const value = typeof field.value === 'string' ? field.value : '';
                const error = showError ? issues?.[name] : undefined;
                const blur = () => {
                  field.onBlur();
                  setTouched(true);
                };
                if (kind === 'checkbox')
                  return (
                    <Checkbox
                      label={label}
                      name={name}
                      ref={field.ref}
                      checked={!!field.value}
                      onChange={(event) => field.onChange(event.target.checked)}
                      onBlur={blur}
                    />
                  );
                if (kind === 'radio')
                  return (
                    <fieldset className={styles.choices}>
                      <legend>{label}</legend>
                      {options?.map(([option, caption, disabled]) => (
                        <Radio
                          key={option}
                          name={name}
                          value={option}
                          label={caption}
                          checked={value === option}
                          disabled={disabled}
                          onChange={field.onChange}
                          onBlur={blur}
                        />
                      ))}
                      {error && (
                        <span role="alert" className={styles.error}>
                          {error}
                        </span>
                      )}
                    </fieldset>
                  );
                const common = {
                  name,
                  label,
                  ref: field.ref,
                  error,
                  value,
                  onBlur: blur,
                  onChange: field.onChange,
                };
                if (kind === 'select')
                  return (
                    <Select {...common}>
                      {options?.map(([value, name]) => (
                        <option key={value} value={value}>
                          {name}
                        </option>
                      ))}
                    </Select>
                  );
                if (kind === 'textarea')
                  return (
                    <Textarea
                      {...common}
                      placeholder={placeholder}
                      maxLength={maxLength}
                      rows={4}
                    />
                  );
                return (
                  <Input
                    {...common}
                    placeholder={placeholder}
                    maxLength={maxLength}
                    inputMode={
                      kind === 'number' ? 'numeric' : kind === 'decimal' ? 'decimal' : undefined
                    }
                  />
                );
              }}
            />
          );
        })}
        {showError && issues?.categories && (
          <p className={styles.error} role="alert">
            {issues.categories}
          </p>
        )}
        {summary && <p className={styles.muted}>{summary}</p>}
        <div className={styles.actions}>
          <Button
            variant="secondary"
            disabled={spec.requiresChange && !isDirty}
            onClick={() => {
              reset();
              onDirty(false);
              onCancel();
            }}
          >
            Отмена
          </Button>
          <Button
            type="submit"
            loading={busy}
            disabled={!command || (spec.requiresChange && !isDirty)}
          >
            {busy ? 'Сохраняем…' : (spec.saveLabel ?? 'Сохранить')}
          </Button>
        </div>
      </fieldset>
    </form>
  );
}
