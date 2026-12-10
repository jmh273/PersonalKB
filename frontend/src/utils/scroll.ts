export interface VerticalRect {
  top: number
  bottom: number
}

// 元素完全在容器上方或下方才算「看不到」;部分露出仍算看得到。
export function isOutOfView(container: VerticalRect, element: VerticalRect): boolean {
  return element.bottom <= container.top || element.top >= container.bottom
}
