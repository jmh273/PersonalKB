// jsdom 不載入圖片:由測試決定哪一張先回來、成功或失敗
export class FakeImage {
  static all: FakeImage[] = []
  static auto = false
  onload: (() => void) | null = null
  onerror: (() => void) | null = null
  private url = ''
  constructor() {
    FakeImage.all.push(this)
  }
  get src(): string {
    return this.url
  }
  set src(value: string) {
    this.url = value
    if (FakeImage.auto) queueMicrotask(() => this.onload?.())
  }
  static urls(): string[] {
    return FakeImage.all.map((i) => i.url)
  }
  static load(url: string): void {
    FakeImage.all.filter((i) => i.url === url).forEach((i) => i.onload?.())
  }
  static fail(url: string): void {
    FakeImage.all.filter((i) => i.url === url).forEach((i) => i.onerror?.())
  }
  static reset(auto = false): void {
    FakeImage.all = []
    FakeImage.auto = auto
  }
}
