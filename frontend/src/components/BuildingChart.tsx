import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import { Maximize2, Minimize2, RotateCcw, ZoomIn, ZoomOut } from 'lucide-react'
import {
  Area,
  CartesianGrid,
  ComposedChart,
  Label,
  Line,
  ReferenceArea,
  ReferenceLine,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from 'recharts'
import type { BuildingProperties, BuildingTimeseries } from '../types/geosentry'

interface BuildingChartProps {
  building: BuildingProperties
  timeseries: BuildingTimeseries
}

type RangePreset = 'all' | '2y' | '1y' | 'custom'

interface ChartDatum {
  date: string
  historical_mm?: number | null
  trend_mm?: number | null
  forecast_mm?: number | null
  ci_range?: [number, number] | null
}

const COLOR_OBSERVED = '#2563EB'
const COLOR_TREND = '#0D9488'
const COLOR_FORECAST = '#DC2626'
const COLOR_CHANGEPOINT = '#7C3AED'
const MIN_ZOOM_POINTS = 8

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

function computeSmoothedTrend(values: number[], halfWindow = 3): number[] {
  return values.map((_, idx) => {
    const start = Math.max(0, idx - halfWindow)
    const end = Math.min(values.length - 1, idx + halfWindow)
    let sum = 0
    for (let i = start; i <= end; i += 1) {
      sum += values[i]
    }
    return Number((sum / (end - start + 1)).toFixed(2))
  })
}

export function BuildingChart({ building, timeseries }: BuildingChartProps) {
  const [preset, setPreset] = useState<RangePreset>('all')
  const [windowIdx, setWindowIdx] = useState<[number, number]>([0, 0])
  const [dragStart, setDragStart] = useState<string | null>(null)
  const [dragEnd, setDragEnd] = useState<string | null>(null)
  const [expanded, setExpanded] = useState(false)

  const inlinePlotRef = useRef<HTMLDivElement>(null)
  const modalPlotRef = useRef<HTMLDivElement>(null)
  const hoverGlobalIdxRef = useRef<number | null>(null)

  // Build full series once per building/timeseries
  const { allData, hasExplicitForecast, hasProjectedLine, lastHistDate } =
    useMemo(() => {
      const hist = timeseries.historical
      if (hist.length === 0) {
        return {
          allData: [] as ChartDatum[],
          hasExplicitForecast: false,
          hasProjectedLine: false,
          lastHistDate: null as string | null,
        }
      }

      const smoothed = computeSmoothedTrend(
        hist.map((p) => p.disp_mm),
        3,
      )

      const points: ChartDatum[] = hist.map((p, i) => ({
        date: p.date,
        historical_mm: p.disp_mm,
        trend_mm: smoothed[i],
        forecast_mm: null,
        ci_range: null,
      }))

      const lastHist = hist[hist.length - 1]
      const lastSmooth = smoothed[smoothed.length - 1]
      const futureForecast = timeseries.forecast.filter(
        (fp) => fp.date > lastHist.date,
      )
      const hasExplicit = futureForecast.length > 0
      let hasProj = false

      if (hasExplicit) {
        points[points.length - 1].forecast_mm = lastHist.disp_mm
        points[points.length - 1].ci_range = [lastHist.disp_mm, lastHist.disp_mm]
        for (const fp of futureForecast) {
          const ci: [number, number] | null =
            fp.lower_95_mm != null && fp.upper_95_mm != null
              ? [fp.lower_95_mm, fp.upper_95_mm]
              : null
          points.push({
            date: fp.date,
            historical_mm: null,
            trend_mm: null,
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
        points[points.length - 1].forecast_mm = lastSmooth ?? lastHist.disp_mm
        if (building.forecast_6m_delta_mm !== null) {
          points.push({
            date: addDays(lastHist.date, 182),
            historical_mm: null,
            trend_mm: null,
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
            trend_mm: null,
            forecast_mm: Number(
              (lastHist.disp_mm + building.forecast_12m_delta_mm).toFixed(2),
            ),
            ci_range: null,
          })
        }
      }

      return {
        allData: points,
        hasExplicitForecast: hasExplicit,
        hasProjectedLine: hasProj,
        lastHistDate: lastHist.date,
      }
    }, [building, timeseries])

  // Reset zoom window when building data changes
  useEffect(() => {
    if (allData.length > 0) {
      setWindowIdx([0, allData.length - 1])
      setPreset('all')
      setDragStart(null)
      setDragEnd(null)
    }
  }, [allData])

  const applyPreset = useCallback(
    (next: 'all' | '2y' | '1y') => {
      if (allData.length === 0 || !lastHistDate) return
      setPreset(next)
      if (next === 'all') {
        setWindowIdx([0, allData.length - 1])
        return
      }
      const cutoff = subtractYears(lastHistDate, next === '1y' ? 1 : 2)
      const idx = allData.findIndex((d) => d.date >= cutoff)
      setWindowIdx([idx >= 0 ? idx : 0, allData.length - 1])
    },
    [allData, lastHistDate],
  )

  const zoomByFactor = useCallback(
    (factor: number, anchorIdx?: number | null) => {
      if (allData.length <= MIN_ZOOM_POINTS) return
      setWindowIdx(([curStart, curEnd]) => {
        const maxIdx = allData.length - 1
        const curSpan = Math.max(1, curEnd - curStart)
        const targetSpan = Math.min(
          maxIdx,
          Math.max(MIN_ZOOM_POINTS - 1, Math.round(curSpan * factor)),
        )

        if (targetSpan >= maxIdx) {
          setPreset('all')
          return [0, maxIdx]
        }

        const anchor =
          anchorIdx != null && anchorIdx >= curStart && anchorIdx <= curEnd
            ? anchorIdx
            : Math.round((curStart + curEnd) / 2)
        const ratio = (anchor - curStart) / curSpan
        let nextStart = Math.round(anchor - ratio * targetSpan)
        let nextEnd = nextStart + targetSpan

        if (nextStart < 0) {
          nextStart = 0
          nextEnd = targetSpan
        }
        if (nextEnd > maxIdx) {
          nextEnd = maxIdx
          nextStart = Math.max(0, maxIdx - targetSpan)
        }

        setPreset('custom')
        return [nextStart, nextEnd]
      })
    },
    [allData.length],
  )

  // Attach non-passive wheel zoom listener so scrolling zooms chart instead of scrolling sidebar
  useEffect(() => {
    const targets = [inlinePlotRef.current, modalPlotRef.current].filter(
      (el): el is HTMLDivElement => el !== null,
    )
    if (targets.length === 0) return

    const onWheel = (e: WheelEvent) => {
      e.preventDefault()
      e.stopPropagation()
      const factor = e.deltaY < 0 ? 0.78 : 1.28
      zoomByFactor(factor, hoverGlobalIdxRef.current)
    }

    for (const el of targets) {
      el.addEventListener('wheel', onWheel, { passive: false })
    }
    return () => {
      for (const el of targets) {
        el.removeEventListener('wheel', onWheel)
      }
    }
  }, [zoomByFactor, expanded])

  const clampedStart = Math.max(0, Math.min(windowIdx[0], allData.length - 1))
  const clampedEnd = Math.max(
    clampedStart,
    Math.min(windowIdx[1], allData.length - 1),
  )
  const visibleData = useMemo(
    () => allData.slice(clampedStart, clampedEnd + 1),
    [allData, clampedStart, clampedEnd],
  )
  const isZoomed =
    allData.length > 0 &&
    (clampedStart > 0 || clampedEnd < allData.length - 1)

  // Dynamic Y domain for visible zoom window + changepoint matching
  const { yDomain, changepointInRange } = useMemo(() => {
    let minVal = 0
    let maxVal = 0
    for (const d of visibleData) {
      for (const v of [d.historical_mm, d.trend_mm, d.forecast_mm]) {
        if (v != null) {
          minVal = Math.min(minVal, v)
          maxVal = Math.max(maxVal, v)
        }
      }
      if (d.ci_range) {
        minVal = Math.min(minVal, d.ci_range[0])
        maxVal = Math.max(maxVal, d.ci_range[1])
      }
    }
    const pad = Math.max(2, (maxVal - minVal) * 0.1)
    const domain: [number, number] = [
      Math.floor(minVal - pad),
      Math.ceil(maxVal + pad),
    ]

    const cp = timeseries.changepoint_date
    let cpMatch: string | null = null
    if (cp && visibleData.length > 0) {
      const firstDate = visibleData[0].date
      const lastDate = visibleData[visibleData.length - 1].date
      if (cp >= firstDate && cp <= lastDate) {
        const nearest = visibleData.reduce((best, curr) =>
          Math.abs(Date.parse(curr.date) - Date.parse(cp)) <
          Math.abs(Date.parse(best.date) - Date.parse(cp))
            ? curr
            : best,
        )
        cpMatch = nearest.date
      }
    }

    return { yDomain: domain, changepointInRange: cpMatch }
  }, [visibleData, timeseries.changepoint_date])

  const finishDragZoom = () => {
    if (!dragStart || !dragEnd || dragStart === dragEnd) {
      setDragStart(null)
      setDragEnd(null)
      return
    }
    const idxA = allData.findIndex((d) => d.date === dragStart)
    const idxB = allData.findIndex((d) => d.date === dragEnd)
    setDragStart(null)
    setDragEnd(null)
    if (idxA < 0 || idxB < 0) return

    const low = Math.min(idxA, idxB)
    const high = Math.max(idxA, idxB)
    if (high - low < 3) return

    setPreset('custom')
    setWindowIdx([low, high])
  }

  const formatAxisDate = (isoDate: string) =>
    visibleData.length <= 35 ? isoDate.slice(2) : isoDate.slice(0, 7)

  if (allData.length === 0) {
    return (
      <div className="rounded-md bg-slate-50 p-4 text-xs text-slate-500">
        No displacement time-series available for this building.
      </div>
    )
  }

  const renderPlot = (
    ref: React.RefObject<HTMLDivElement>,
    heightClass: string,
  ) => (
    <div
      ref={ref}
      title="Scroll wheel or drag across chart to zoom"
      className={`${heightClass} w-full select-none cursor-crosshair`}
    >
      <ResponsiveContainer width="100%" height="100%">
        <ComposedChart
          data={visibleData}
          margin={{ top: 8, right: 10, bottom: 4, left: 0 }}
          onMouseDown={(state) => {
            if (state?.activeLabel) {
              setDragStart(String(state.activeLabel))
              setDragEnd(String(state.activeLabel))
            }
          }}
          onMouseMove={(state) => {
            if (state?.activeTooltipIndex != null) {
              hoverGlobalIdxRef.current =
                clampedStart + Number(state.activeTooltipIndex)
            }
            if (dragStart && state?.activeLabel) {
              setDragEnd(String(state.activeLabel))
            }
          }}
          onMouseUp={finishDragZoom}
          onMouseLeave={() => {
            hoverGlobalIdxRef.current = null
            if (dragStart) {
              setDragStart(null)
              setDragEnd(null)
            }
          }}
        >
          <CartesianGrid stroke="#E2E8F0" strokeDasharray="2 2" />
          <XAxis
            dataKey="date"
            tickFormatter={formatAxisDate}
            tick={{ fontSize: 10, fill: '#475569' }}
            tickSize={4}
            tickLine={{ stroke: '#94A3B8' }}
            axisLine={{ stroke: '#94A3B8' }}
            minTickGap={30}
          />
          <YAxis
            width={42}
            domain={yDomain}
            allowDataOverflow
            tick={{ fontSize: 10, fill: '#475569' }}
            tickSize={4}
            tickLine={{ stroke: '#94A3B8' }}
            axisLine={{ stroke: '#94A3B8' }}
            tickFormatter={(v: number) => `${v}`}
          >
            <Label
              value="mm"
              angle={-90}
              position="insideLeft"
              offset={6}
              style={{ fontSize: 10, fill: '#64748B' }}
            />
          </YAxis>

          <ReferenceLine
            y={0}
            stroke="#64748B"
            strokeWidth={1}
            strokeDasharray="4 3"
          />

          {changepointInRange && (
            <ReferenceLine
              x={changepointInRange}
              stroke={COLOR_CHANGEPOINT}
              strokeWidth={1.25}
              strokeDasharray="4 2"
              label={{
                value: 'CP',
                position: 'insideTopRight',
                fill: COLOR_CHANGEPOINT,
                fontSize: 10,
                fontWeight: 600,
              }}
            />
          )}

          {dragStart && dragEnd && (
            <ReferenceArea
              x1={dragStart}
              x2={dragEnd}
              fill={COLOR_OBSERVED}
              fillOpacity={0.12}
              stroke={COLOR_OBSERVED}
              strokeOpacity={0.45}
            />
          )}

          <Tooltip
            content={({ active, payload, label }) => {
              if (dragStart || !active || !payload || payload.length === 0) {
                return null
              }
              const row = payload[0]?.payload as ChartDatum | undefined
              if (!row) return null
              return (
                <div className="rounded border border-slate-300 bg-white px-2.5 py-2 shadow-sm text-xs tabular-nums">
                  <div className="font-semibold text-slate-900 border-b border-slate-100 pb-1 mb-1">
                    {label}
                  </div>
                  {row.historical_mm != null && (
                    <div className="flex items-center justify-between gap-4">
                      <span className="flex items-center gap-1.5 text-slate-600">
                        <span
                          className="h-2 w-2 rounded-full"
                          style={{ backgroundColor: COLOR_OBSERVED }}
                        />
                        Observed:
                      </span>
                      <span className="font-medium text-slate-900">
                        {row.historical_mm.toFixed(2)} mm
                      </span>
                    </div>
                  )}
                  {row.trend_mm != null && (
                    <div className="mt-0.5 flex items-center justify-between gap-4">
                      <span className="flex items-center gap-1.5 text-slate-600">
                        <span
                          className="h-0.5 w-2.5"
                          style={{ backgroundColor: COLOR_TREND }}
                        />
                        Trend (MA):
                      </span>
                      <span className="font-medium text-slate-900">
                        {row.trend_mm.toFixed(2)} mm
                      </span>
                    </div>
                  )}
                  {row.forecast_mm != null && row.historical_mm == null && (
                    <div className="mt-0.5 flex items-center justify-between gap-4">
                      <span className="flex items-center gap-1.5 text-slate-600">
                        <span
                          className="h-2 w-2 rounded-full"
                          style={{ backgroundColor: COLOR_FORECAST }}
                        />
                        Forecast:
                      </span>
                      <span
                        className="font-semibold"
                        style={{ color: COLOR_FORECAST }}
                      >
                        {row.forecast_mm.toFixed(2)} mm
                      </span>
                    </div>
                  )}
                  {row.ci_range && (
                    <div className="mt-1 text-[11px] text-slate-500">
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
              fill={COLOR_FORECAST}
              fillOpacity={0.14}
              isAnimationActive={false}
            />
          )}

          <Line
            type="linear"
            dataKey="historical_mm"
            stroke="#93C5FD"
            strokeWidth={1}
            dot={{
              r: visibleData.length <= 45 ? 2.4 : 1.7,
              fill: COLOR_OBSERVED,
              strokeWidth: 0,
            }}
            activeDot={{
              r: 3.5,
              fill: COLOR_OBSERVED,
              stroke: '#FFFFFF',
              strokeWidth: 1.5,
            }}
            connectNulls={false}
            isAnimationActive={false}
          />

          <Line
            type="monotone"
            dataKey="trend_mm"
            stroke={COLOR_TREND}
            strokeWidth={2}
            dot={false}
            activeDot={false}
            connectNulls={false}
            isAnimationActive={false}
          />

          {(hasExplicitForecast || hasProjectedLine) && (
            <Line
              type="monotone"
              dataKey="forecast_mm"
              stroke={COLOR_FORECAST}
              strokeWidth={2}
              strokeDasharray="5 3"
              dot={{ r: 2.5, fill: COLOR_FORECAST, strokeWidth: 0 }}
              activeDot={{
                r: 4,
                fill: COLOR_FORECAST,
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
  )

  const renderControls = (isModal: boolean) => (
    <div className="flex items-center justify-between gap-2 mb-2">
      <div className="min-w-0">
        <div className="text-xs font-semibold text-slate-900">
          SBAS-InSAR Displacement Curve
        </div>
        <div className="text-[11px] text-slate-500 tabular-nums truncate">
          {visibleData[0]?.date} → {visibleData[visibleData.length - 1]?.date} (
          {visibleData.length} pts)
        </div>
      </div>

      <div className="flex items-center gap-1 shrink-0">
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
              onClick={() => applyPreset(opt.id)}
              className={`px-1.5 py-0.5 text-[11px] rounded transition-colors cursor-pointer ${
                preset === opt.id
                  ? 'bg-white text-slate-900 font-medium shadow-2xs'
                  : 'text-slate-600 hover:text-slate-900'
              }`}
            >
              {opt.label}
            </button>
          ))}
        </div>

        <button
          type="button"
          onClick={() => zoomByFactor(0.7)}
          title="Zoom in"
          aria-label="Zoom in"
          className="h-6 w-6 rounded bg-slate-100 hover:bg-slate-200 text-slate-700 flex items-center justify-center cursor-pointer"
        >
          <ZoomIn className="h-3.5 w-3.5" />
        </button>
        <button
          type="button"
          onClick={() => zoomByFactor(1.4)}
          title="Zoom out"
          aria-label="Zoom out"
          className="h-6 w-6 rounded bg-slate-100 hover:bg-slate-200 text-slate-700 flex items-center justify-center cursor-pointer"
        >
          <ZoomOut className="h-3.5 w-3.5" />
        </button>
        {isZoomed && (
          <button
            type="button"
            onClick={() => applyPreset('all')}
            title="Reset zoom"
            aria-label="Reset zoom"
            className="h-6 w-6 rounded bg-slate-100 hover:bg-slate-200 text-slate-700 flex items-center justify-center cursor-pointer"
          >
            <RotateCcw className="h-3 w-3" />
          </button>
        )}
        <button
          type="button"
          onClick={() => setExpanded(!isModal)}
          title={isModal ? 'Minimize chart' : 'Expand chart'}
          aria-label={isModal ? 'Minimize chart' : 'Expand chart'}
          className="h-6 w-6 rounded bg-slate-100 hover:bg-slate-200 text-slate-700 flex items-center justify-center cursor-pointer"
        >
          {isModal ? (
            <Minimize2 className="h-3.5 w-3.5" />
          ) : (
            <Maximize2 className="h-3.5 w-3.5" />
          )}
        </button>
      </div>
    </div>
  )

  const renderLegend = () => (
    <div className="mt-2 pt-2 border-t border-slate-100 flex flex-wrap items-center justify-between gap-2 text-[11px] text-slate-600">
      <div className="flex flex-wrap items-center gap-x-3 gap-y-1">
        <span className="flex items-center gap-1.5">
          <span
            className="inline-block h-2 w-2 rounded-full"
            style={{ backgroundColor: COLOR_OBSERVED }}
          />
          Observed
        </span>
        <span className="flex items-center gap-1.5">
          <span
            className="inline-block h-0.5 w-3.5"
            style={{ backgroundColor: COLOR_TREND }}
          />
          Smoothed Trend
        </span>
        {(hasExplicitForecast || hasProjectedLine) && (
          <span className="flex items-center gap-1.5">
            <span
              className="inline-block h-0.5 w-3.5 border-t-2 border-dashed"
              style={{ borderColor: COLOR_FORECAST }}
            />
            {hasExplicitForecast ? 'Forecast (95% CI)' : '6m/12m Forecast'}
          </span>
        )}
        {changepointInRange && (
          <span className="flex items-center gap-1.5">
            <span
              className="inline-block h-2.5 w-0.5 border-l border-dashed"
              style={{ borderColor: COLOR_CHANGEPOINT }}
            />
            Changepoint
          </span>
        )}
      </div>
      <span className="text-[10px] text-slate-400">
        Scroll or drag box to zoom
      </span>
    </div>
  )

  return (
    <>
      <div className="rounded-md border border-slate-200 bg-white p-3">
        {renderControls(false)}
        {renderPlot(inlinePlotRef, 'h-52')}
        {renderLegend()}
      </div>

      {expanded && (
        <div
          className="fixed inset-0 z-50 bg-slate-900/35 flex items-center justify-center p-6"
          onClick={() => setExpanded(false)}
        >
          <div
            className="w-full max-w-4xl rounded-md border border-slate-200 bg-white p-5 shadow-lg"
            onClick={(e) => e.stopPropagation()}
          >
            <div className="mb-3 pb-2 border-b border-slate-100 flex items-center justify-between">
              <span className="text-sm font-semibold text-slate-900">
                {building.building_id} · {building.cluster_name} (Scatterer{' '}
                {building.ps_ids ?? 'N/A'})
              </span>
              <span className="text-xs text-slate-500">
                {building.hazard_label}
              </span>
            </div>
            {renderControls(true)}
            {renderPlot(modalPlotRef, 'h-96')}
            {renderLegend()}
          </div>
        </div>
      )}
    </>
  )
}
