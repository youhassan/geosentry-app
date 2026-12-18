import { useMemo, useState } from 'react'
import {
  Area,
  CartesianGrid,
  ComposedChart,
  Line,
  ReferenceLine,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from 'recharts'
import { HAZARD_META } from '../lib/constants'
import type { BuildingProperties, BuildingTimeseries } from '../types/geosentry'

interface BuildingChartProps {
  building: BuildingProperties
  timeseries: BuildingTimeseries
}

type RangeFilter = 'all' | '2y' | '1y'

interface ChartDatum {
  date: string
  historical_mm?: number | null
  forecast_mm?: number | null
  ci_range?: [number, number] | null
}

function addDays(isoDate: string, days: number): string {
  const d = new Date(`${isoDate}T00:00:00Z`)
  d.setUTCDate(d.getUTCDate() + days)
  return d.toISOString().slice(0, 10)
}

function subtractYears(isoDate: string, years: number): string {
  const d = new Date(`${isoDate}T00:00:00Z`)
  d.setUTCFullYear(d.getUTCFullYear() - years)
  return d.toISOString().slice(0, 10)
}

function formatAxisDate(isoDate: string): string {
  return isoDate.slice(0, 7)
}

export function BuildingChart({ building, timeseries }: BuildingChartProps) {
  const [range, setRange] = useState<RangeFilter>('all')
  const hazardColor = HAZARD_META[building.hazard_level].color

  const { data, hasExplicitForecast, hasProjectedLine, changepointInRange } =
    useMemo(() => {
      const hist = timeseries.historical
      if (hist.length === 0) {
        return {
          data: [] as ChartDatum[],
          hasExplicitForecast: false,
          hasProjectedLine: false,
          changepointInRange: null as string | null,
        }
      }

      const lastHist = hist[hist.length - 1]
      const cutoff =
        range === '1y'
          ? subtractYears(lastHist.date, 1)
          : range === '2y'
            ? subtractYears(lastHist.date, 2)
            : null

      const filteredHist = cutoff
        ? hist.filter((p) => p.date >= cutoff)
        : hist

      const points: ChartDatum[] = filteredHist.map((p) => ({
        date: p.date,
        historical_mm: p.disp_mm,
        forecast_mm: null,
        ci_range: null,
      }))

      const hasExplicit = timeseries.forecast.length > 0
      let hasProj = false

      if (hasExplicit) {
        points[points.length - 1].forecast_mm = lastHist.disp_mm
        for (const fp of timeseries.forecast) {
          const ci: [number, number] | null =
            fp.lower_95_mm != null && fp.upper_95_mm != null
              ? [fp.lower_95_mm, fp.upper_95_mm]
              : null
          points.push({
            date: fp.date,
            historical_mm: null,
            forecast_mm: fp.predicted_mm,
            ci_range: ci,
          })
        }
      } else if (
        building.has_forecast &&
        (building.forecast_6m_delta_mm !== null ||
          building.forecast_12m_delta_mm !== null)
      ) {
        hasProj = true
        points[points.length - 1].forecast_mm = lastHist.disp_mm
        if (building.forecast_6m_delta_mm !== null) {
          points.push({
            date: addDays(lastHist.date, 182),
            historical_mm: null,
            forecast_mm: Number(
              (lastHist.disp_mm + building.forecast_6m_delta_mm).toFixed(2),
            ),
            ci_range: null,
          })
        }
        if (building.forecast_12m_delta_mm !== null) {
          points.push({
            date: addDays(lastHist.date, 365),
            historical_mm: null,
            forecast_mm: Number(
              (lastHist.disp_mm + building.forecast_12m_delta_mm).toFixed(2),
            ),
            ci_range: null,
          })
        }
      }

      const cp = timeseries.changepoint_date
      let cpMatch: string | null = null
      if (cp && filteredHist.length > 0) {
        const firstDate = filteredHist[0].date
        if (cp >= firstDate && cp <= lastHist.date) {
          const nearest = filteredHist.reduce((best, curr) =>
            Math.abs(Date.parse(curr.date) - Date.parse(cp)) <
            Math.abs(Date.parse(best.date) - Date.parse(cp))
              ? curr
              : best,
          )
          cpMatch = nearest.date
        }
      }

      return {
        data: points,
        hasExplicitForecast: hasExplicit,
        hasProjectedLine: hasProj,
        changepointInRange: cpMatch,
      }
    }, [building, timeseries, range])

  if (data.length === 0) {
    return (
      <div className="rounded-md bg-slate-50 p-4 text-xs text-slate-500">
        No displacement time-series available for this building.
      </div>
    )
  }

  return (
    <div className="rounded-md border border-slate-200 bg-white p-3">
      {/* Chart Header + Range Switcher */}
      <div className="flex items-center justify-between gap-2 mb-2">
        <div>
          <div className="text-xs font-semibold text-slate-900">
            Displacement Time Series (mm)
          </div>
          <div className="text-[11px] text-slate-500 tabular-nums">
            {timeseries.historical.length} Sentinel-1 acquisitions
          </div>
        </div>

        <div className="flex items-center rounded bg-slate-100 p-0.5">
          {(
            [
              { id: 'all', label: 'All' },
              { id: '2y', label: '2Y' },
              { id: '1y', label: '1Y' },
            ] as const
          ).map((opt) => (
            <button
              key={opt.id}
              type="button"
              onClick={() => setRange(opt.id)}
              className={`px-2 py-0.5 text-[11px] rounded transition-colors cursor-pointer ${
                range === opt.id
                  ? 'bg-white text-slate-900 font-medium shadow-2xs'
                  : 'text-slate-600 hover:text-slate-900'
              }`}
            >
              {opt.label}
            </button>
          ))}
        </div>
      </div>

      {/* Recharts Canvas */}
      <div className="h-48 w-full">
        <ResponsiveContainer width="100%" height="100%">
          <ComposedChart
            data={data}
            margin={{ top: 6, right: 8, bottom: 2, left: -16 }}
          >
            <CartesianGrid stroke="#E2E8F0" strokeDasharray="3 3" vertical={false} />
            <XAxis
              dataKey="date"
              tickFormatter={formatAxisDate}
              tick={{ fontSize: 10, fill: '#64748B' }}
              tickLine={false}
              axisLine={{ stroke: '#CBD5E1' }}
              minTickGap={34}
            />
            <YAxis
              tick={{ fontSize: 10, fill: '#64748B' }}
              tickLine={false}
              axisLine={false}
              tickFormatter={(v: number) => `${v}`}
            />
            <ReferenceLine y={0} stroke="#CBD5E1" strokeDasharray="4 4" />
            {changepointInRange && (
              <ReferenceLine
                x={changepointInRange}
                stroke="#475569"
                strokeDasharray="3 3"
                label={{
                  value: 'Changepoint',
                  position: 'insideTopRight',
                  fill: '#475569',
                  fontSize: 10,
                }}
              />
            )}
            <Tooltip
              content={({ active, payload, label }) => {
                if (!active || !payload || payload.length === 0) return null
                const row = payload[0]?.payload as ChartDatum | undefined
                if (!row) return null
                return (
                  <div className="rounded-md border border-slate-200 bg-white px-2.5 py-2 shadow-sm text-xs tabular-nums">
                    <div className="font-semibold text-slate-900">{label}</div>
                    {row.historical_mm != null && (
                      <div className="mt-1 flex items-center justify-between gap-3 text-slate-700">
                        <span>Observed:</span>
                        <span className="font-medium text-slate-900">
                          {row.historical_mm.toFixed(2)} mm
                        </span>
                      </div>
                    )}
                    {row.forecast_mm != null && row.historical_mm == null && (
                      <div className="mt-1 flex items-center justify-between gap-3 text-slate-700">
                        <span>Forecast:</span>
                        <span
                          className="font-medium"
                          style={{ color: hazardColor }}
                        >
                          {row.forecast_mm.toFixed(2)} mm
                        </span>
                      </div>
                    )}
                    {row.ci_range && (
                      <div className="mt-0.5 text-[11px] text-slate-500">
                        95% CI: [{row.ci_range[0].toFixed(1)},{' '}
                        {row.ci_range[1].toFixed(1)}] mm
                      </div>
                    )}
                  </div>
                )
              }}
            />

            {hasExplicitForecast && (
              <Area
                type="monotone"
                dataKey="ci_range"
                stroke="none"
                fill={hazardColor}
                fillOpacity={0.14}
                isAnimationActive={false}
              />
            )}

            <Line
              type="monotone"
              dataKey="historical_mm"
              stroke="#0F172A"
              strokeWidth={1.75}
              dot={false}
              activeDot={{
                r: 3.5,
                fill: '#0F172A',
                stroke: '#FFFFFF',
                strokeWidth: 1.5,
              }}
              connectNulls={false}
              isAnimationActive={false}
            />

            {(hasExplicitForecast || hasProjectedLine) && (
              <Line
                type="monotone"
                dataKey="forecast_mm"
                stroke={hazardColor}
                strokeWidth={2}
                strokeDasharray="5 3"
                dot={{ r: 2.5, fill: hazardColor, strokeWidth: 0 }}
                activeDot={{
                  r: 4,
                  fill: hazardColor,
                  stroke: '#FFFFFF',
                  strokeWidth: 1.5,
                }}
                connectNulls={false}
                isAnimationActive={false}
              />
            )}
          </ComposedChart>
        </ResponsiveContainer>
      </div>

      {/* Minimal Flat Legend */}
      <div className="mt-2 pt-2 border-t border-slate-100 flex flex-wrap items-center justify-between gap-2 text-[11px] text-slate-600">
        <div className="flex items-center gap-3">
          <span className="flex items-center gap-1.5">
            <span className="inline-block h-0.5 w-3.5 bg-slate-900" />
            Observed PS-InSAR
          </span>
          {(hasExplicitForecast || hasProjectedLine) && (
            <span className="flex items-center gap-1.5">
              <span
                className="inline-block h-0.5 w-3.5 border-t-2 border-dashed"
                style={{ borderColor: hazardColor }}
              />
              {hasExplicitForecast ? '12m Forecast (95% CI)' : '6m / 12m Projected'}
            </span>
          )}
        </div>
        {!building.has_forecast && (
          <span className="text-[10px] text-slate-400">
            Forecast pending for this cluster
          </span>
        )}
      </div>
    </div>
  )
}
