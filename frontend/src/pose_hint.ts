export function poseInstruction(name: string, angle: string, target?: string): string {
  return `将${target || '当前角色'}调整为一个确定姿势：${name}；${angle}机位。统一改写相应姿势和身体细节，不叠加旧动作；保留人物身份、衣着和场景，未指定的人物保持原动作。`
}
export function replacePoseHint(text: string, hint: string): string {
  const rest = text
    .split('\n')
    .filter((line) => !line.startsWith('姿势参考：'))
    .join('\n')
    .trim()
  return [rest, '姿势参考：' + hint].filter(Boolean).join('\n')
}
