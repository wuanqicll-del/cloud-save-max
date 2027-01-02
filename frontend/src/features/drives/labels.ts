const names: Record<string, string> = {
  quark: '夸克网盘', '115': '115 网盘', baidu: '百度网盘', xunlei: '迅雷云盘', aliyun: '阿里云盘',
  uc: 'UC 网盘', '123pan': '123 云盘', cloud189: '天翼云盘', cloud139: '移动云盘', guangya: '光鸭云盘',
}

export function driveLabel(type?: string | null) {
  return type ? names[type] || type : '自动'
}
