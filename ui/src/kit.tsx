/**
 * The app's form controls, built on BoardUI components (src/components/base) and kept to the
 * plain props the pages already pass: value and onChange with an event for text, a string for choices.
 */
import { useState, type CSSProperties } from "react";
import { Dropdown, type DropdownItem } from "@/components/ui/dropdown";
import { InputBase, type InputBaseProps } from "@/components/base/input/input";
import { TextareaBase, type TextareaBaseProps } from "@/components/base/textarea/textarea";
import { cx } from "@/utils/cx";

export { Button } from "@/components/base/buttons/button";

/** A one-line text box. Takes the same props as an <input>. */
export function TextInput({ className, fieldClassName, ...props }: InputBaseProps) {
  return <InputBase {...props} className={className} fieldClassName={cx("w-full", fieldClassName)} />;
}

/** A text box for several lines. Takes the same props as a <textarea>. */
export function TextArea(props: TextareaBaseProps) {
  return <TextareaBase resize="vertical" {...props} />;
}

export interface Option {
  value: string;
  label: string;
}
interface ChoiceProps {
  id?: string;
  name?: string;
  value?: string;
  defaultValue?: string;
  onChange?: (value: string) => void;
  options?: Option[];
  /** Options shown under a heading, after the plain ones. */
  groups?: { label: string; options: Option[] }[];
  disabled?: boolean;
  className?: string;
  triggerClassName?: string;
  size?: "sm" | "md";
  style?: CSSProperties;
  "aria-label"?: string;
  "aria-labelledby"?: string;
  "aria-describedby"?: string;
  "aria-invalid"?: boolean;
}

/**
 * A menu of fixed choices: the animated dropdown in components/ui/dropdown.tsx, showing the chosen
 * option. `name` makes it part of a form, like a <select>.
 */
export function Choice({ value, defaultValue, onChange, options = [], groups = [], disabled, className, triggerClassName, size, name, style, ...props }: ChoiceProps) {
  const [own, setOwn] = useState(defaultValue);
  const items: DropdownItem[] = [
    ...options,
    ...groups.flatMap((group) => [{ value: `heading:${group.label}`, label: group.label, heading: true }, ...group.options]),
  ];
  return (
    <div className={cx("inline-block", className)} style={style}>
      <Dropdown
        display="value"
        items={items}
        value={value ?? own}
        onChange={(next) => {
          setOwn(next);
          onChange?.(next);
        }}
        label={props["aria-label"]}
        disabled={disabled}
        size={size}
        className="w-full"
        triggerClassName={triggerClassName}
        id={props.id}
        aria-labelledby={props["aria-labelledby"]}
        aria-describedby={props["aria-describedby"]}
        aria-invalid={props["aria-invalid"]}
      />
      {name && <input type="hidden" name={name} value={value ?? own ?? ""} />}
    </div>
  );
}
