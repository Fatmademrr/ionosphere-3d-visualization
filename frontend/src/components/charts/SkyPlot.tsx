import { useState } from 'react'
import type { SkyMap } from '../../api/types'
import { blueScale, niceCeil, rgbToHex } from '../../lib/colormap'
import { formatNumber } from '../../lib/format'
import { ColorBar } from '../ColorBar'

interface Props {
  sky: SkyMap
  labels: { stec: string; delay: string; azimuth: string; elevation: string }
}

const S = 220
const C = S / 2
const R = S / 2 - 18

const radius = (el: number) => (R * (90 - el)) / 90
function point(az: number, el: number): [number, number] {
  const a = (az * Math.PI) / 180
  return [C + radius(el) * Math.sin(a), C - radius(el) * Math.cos(a)]
}

/** Polar sky plot above a station: zenith in the centre, north up, cells coloured by slant TEC. */
export function SkyPlot({ sky, labels }: Props) {
  const [hover, setHover] = useState<{ i: number; j: number } | null>(null)
  // own range (not the map's): low elevations see 2-3x the zenith TEC, so a 0-based scale would
  // flatten the pattern above one station
  const values = sky.stec.flat().filter((v): v is number => v !== null && Number.isFinite(v))
  const max = niceCeil(Math.max(1, ...values))
  const step = niceCeil(max / 5)
  const min = Math.min(max - step, Math.floor(Math.min(max, ...values) / step) * step)
  const azStep = sky.az.length > 1 ? sky.az[1] - sky.az[0] : 10
  const cells: { i: number; j: number; d: string; fill: string }[] = []
  sky.az.forEach((az, i) => {
    sky.el.forEach((el, j) => {
      const v = sky.stec[i][j]
      if (v === null) return
      const elLo = j === 0 ? el : (sky.el[j - 1] + el) / 2
      const elHi = j === sky.el.length - 1 ? 90 : (el + sky.el[j + 1]) / 2
      const a0 = az - azStep / 2
      const a1 = az + azStep / 2
      const [x1, y1] = point(a0, elLo)
      const [x2, y2] = point(a1, elLo)
      const [x3, y3] = point(a1, elHi)
      const [x4, y4] = point(a0, elHi)
      const d = `M${x1},${y1}A${radius(elLo)},${radius(elLo)} 0 0 1 ${x2},${y2}L${x3},${y3}A${radius(elHi)},${radius(elHi)} 0 0 0 ${x4},${y4}Z`
      cells.push({ i, j, d, fill: rgbToHex(blueScale.at((v - min) / (max - min))) })
    })
  })
  const h = hover
    ? {
        az: sky.az[hover.i],
        el: sky.el[hover.j],
        stec: sky.stec[hover.i][hover.j],
        delay: sky.delay_l1_m[hover.i][hover.j],
      }
    : null

  return (
    <div className="chart sky">
      <div className="chart-plot">
        <svg viewBox={`0 0 ${S} ${S}`} role="img" aria-label={labels.stec}>
          {cells.map((c) => (
            <path
              key={`${c.i}-${c.j}`}
              d={c.d}
              fill={c.fill}
              stroke={hover && hover.i === c.i && hover.j === c.j ? '#1a212b' : 'none'}
              onPointerEnter={() => setHover({ i: c.i, j: c.j })}
              onPointerLeave={() => setHover(null)}
            />
          ))}
          {[0, 30, 60].map((el) => (
            <circle key={el} cx={C} cy={C} r={radius(el)} fill="none" className="grid" />
          ))}
          {['N', 'E', 'S', 'W'].map((label, k) => {
            const [x, y] = point(k * 90, -12)
            return (
              <text key={label} className="tick" x={x} y={y + 3} textAnchor="middle">
                {label}
              </text>
            )
          })}
          <text className="tick" x={C + 3} y={C - radius(30) + 10}>
            30°
          </text>
          <text className="tick" x={C + 3} y={C - radius(60) + 10}>
            60°
          </text>
        </svg>
        {h && (
          <div className="tooltip" style={{ left: '50%', top: '4%' }}>
            <div className="tooltip-row">
              <strong>{formatNumber(h.stec)} TECU</strong>
              <span>{labels.stec}</span>
            </div>
            <div className="tooltip-row">
              <strong>{formatNumber(h.delay)} m</strong>
              <span>{labels.delay}</span>
            </div>
            <div className="tooltip-row">
              <span>
                {labels.azimuth} {h.az}° · {labels.elevation} {h.el}°
              </span>
            </div>
          </div>
        )}
      </div>
      <ColorBar scale={blueScale} range={[min, max]} unit="TECU" label={labels.stec} />
    </div>
  )
}
