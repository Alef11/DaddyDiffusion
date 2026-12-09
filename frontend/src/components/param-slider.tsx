import { useEffect, useState } from "react"
import { Input } from "@/components/ui/input"
import { Label } from "@/components/ui/label"
import { Slider } from "@/components/ui/slider"
import { Tooltip, TooltipContent, TooltipTrigger } from "@/components/ui/tooltip"
import { Info } from "lucide-react"

interface Props {
  label: string
  hint?: string
  value: number
  min: number
  max: number
  step?: number
  inputMax?: number
  disabled?: boolean
  onChange: (v: number) => void
}

export function ParamSlider({ label, hint, value, min, max, step = 1, inputMax, disabled, onChange }: Props) {
  const [text, setText] = useState(String(value))
  useEffect(() => setText(String(value)), [value])
  const decimals = step < 1 ? String(step).split(".")[1]?.length ?? 1 : 0

  const commit = () => {
    const n = Number(text)
    if (Number.isFinite(n)) {
      const clamped = Math.min(inputMax ?? max, Math.max(min, n))
      onChange(Number(clamped.toFixed(decimals)))
    } else setText(String(value))
  }

  return (
    <div className="space-y-2">
      <div className="flex items-center justify-between gap-2">
        <Label className="flex items-center gap-1 text-xs font-medium text-muted-foreground">
          {label}
          {hint && (
            <Tooltip>
              <TooltipTrigger asChild>
                <Info className="size-3 opacity-60" />
              </TooltipTrigger>
              <TooltipContent className="max-w-64">{hint}</TooltipContent>
            </Tooltip>
          )}
        </Label>
        <Input
          className="h-7 w-20 text-right tabular-nums"
          value={text}
          disabled={disabled}
          inputMode="decimal"
          onChange={(e) => setText(e.target.value)}
          onBlur={commit}
          onKeyDown={(e) => e.key === "Enter" && commit()}
        />
      </div>
      <Slider
        value={[Math.min(max, value)]}
        min={min}
        max={max}
        step={step}
        disabled={disabled}
        onValueChange={([v]) => onChange(Number(v.toFixed(decimals)))}
      />
    </div>
  )
}
