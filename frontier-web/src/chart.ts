// 평가액 그래프 계산(그리기와 분리해 테스트): 눈금, 기준선 끊긴 구간 처리.

/** min~max를 덮는 보기 좋은 눈금 (1·2·5의 배수, 약 4칸) */
export function ticks(min: number, max: number): number[] {
  const span = max - min || Math.abs(max) * 0.02 || 1
  const power = 10 ** Math.floor(Math.log10(span / 4))
  const step = [1, 2, 5, 10].map((n) => n * power).find((s) => span / s <= 5)!
  const first = Math.floor(min / step)
  const last = Math.max(Math.ceil(max / step), first + 1)
  return Array.from({ length: last - first + 1 }, (_, i) => (first + i) * step)
}

/** null에서 선을 끊는 SVG path */
export function linePath(values: (number | null)[], x: (i: number) => number, y: (v: number) => number): string {
  let path = ''
  values.forEach((value, i) => {
    if (value === null) return
    const move = i === 0 || values[i - 1] === null
    path += `${move ? 'M' : 'L'}${x(i).toFixed(1)},${y(value).toFixed(1)}`
  })
  return path
}
