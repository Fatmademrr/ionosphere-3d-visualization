import { describe, expect, it } from 'vitest'
import {
  azElDirection,
  latLonToVec3,
  lineOfSight,
  sampleGrid,
  subsolarPoint,
  vec3ToLatLon,
} from './geo'

describe('geo', () => {
  it('round-trips latitude and longitude', () => {
    for (const [lat, lon] of [
      [0, 0],
      [39.9, 32.8],
      [-45, -120],
      [89, 179],
    ]) {
      const back = vec3ToLatLon(latLonToVec3(lat, lon, 1.3))
      expect(back.lat).toBeCloseTo(lat, 6)
      expect(back.lon).toBeCloseTo(lon, 6)
      expect(back.r).toBeCloseTo(1.3, 9)
    }
  })

  it('puts the subsolar point where the Sun is', () => {
    const june = subsolarPoint(new Date('2024-06-20T12:00:00Z'))
    expect(june.lat).toBeCloseTo(23.4, 0)
    expect(Math.abs(june.lon)).toBeLessThan(2)
    const evening = subsolarPoint(new Date('2024-03-20T18:00:00Z'))
    expect(Math.abs(evening.lat)).toBeLessThan(1)
    expect(evening.lon).toBeCloseTo(-90, -1)
  })

  it('points rays up, north and east correctly', () => {
    const up = azElDirection(10, 20, 0, 90)
    const ll = vec3ToLatLon(up)
    expect(ll.lat).toBeCloseTo(10, 6)
    expect(ll.lon).toBeCloseTo(20, 6)
    const north = lineOfSight(0, 0, 0, 10, 1000, 4)
    expect(north[4].lat).toBeGreaterThan(5)
    expect(north[4].h).toBeCloseTo(1000, 3)
    const east = lineOfSight(0, 0, 90, 10, 1000, 4)
    expect(east[4].lon).toBeGreaterThan(5)
  })

  it('samples a grid bilinearly across the dateline and skips missing cells', () => {
    const values = new Float32Array([0, 10, 20, 30, 0, 10, 20, 30])
    // 2 latitudes (-10, 10) x 4 longitudes (-180, -90, 0, 90)
    expect(sampleGrid(values, [2, 4], -10, 20, -180, 90, 0, -135)).toBeCloseTo(5)
    expect(sampleGrid(values, [2, 4], -10, 20, -180, 90, 0, 135)).toBeCloseTo(15)
    values[1] = NaN
    values[5] = NaN
    expect(sampleGrid(values, [2, 4], -10, 20, -180, 90, 0, -170)).toBeCloseTo(0)
  })
})
