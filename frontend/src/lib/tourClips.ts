/** The two short voices in the tour (public/tour, made with Echo's own voices): when each word is said, in thousandths
 * of a second. The texts are from The Secret Garden and Alice's Adventures in Wonderland, both free to use. */

export type Speaker = 'narrator' | 'alice' | 'cat';
export interface ClipWord {
  from: number;
  to: number;
  text: string;
  /** What lights up together: a sentence, or what one speaker says. */
  part: number;
  who?: Speaker;
  /** A new line starts here. */
  opens?: boolean;
}

export const LISTEN_WORDS: readonly ClipWord[] = [
  { from: 250, to: 362, text: 'It', part: 0 },
  { from: 362, to: 525, text: 'was', part: 0 },
  { from: 525, to: 662, text: 'the', part: 0 },
  { from: 662, to: 1375, text: 'sweetest,', part: 0 },
  { from: 1475, to: 1775, text: 'most', part: 0 },
  { from: 1775, to: 2650, text: 'mysterious-looking', part: 0 },
  { from: 2650, to: 3112, text: 'place', part: 0 },
  { from: 3112, to: 3338, text: 'any', part: 0 },
  { from: 3338, to: 3475, text: 'one', part: 0 },
  { from: 3475, to: 3588, text: 'could', part: 0 },
  { from: 3588, to: 4600, text: 'imagine.', part: 0 },
  { from: 4762, to: 4900, text: 'The', part: 1 },
  { from: 4900, to: 5188, text: 'high', part: 1 },
  { from: 5188, to: 5612, text: 'walls', part: 1 },
  { from: 5612, to: 5825, text: 'which', part: 1 },
  { from: 5825, to: 6038, text: 'shut', part: 1 },
  { from: 6038, to: 6125, text: 'it', part: 1 },
  { from: 6125, to: 6400, text: 'in', part: 1 },
  { from: 6400, to: 6562, text: 'were', part: 1 },
  { from: 6562, to: 6975, text: 'covered', part: 1 },
  { from: 6975, to: 7112, text: 'with', part: 1 },
  { from: 7112, to: 7238, text: 'the', part: 1 },
  { from: 7238, to: 7650, text: 'leafless', part: 1 },
  { from: 7650, to: 8062, text: 'stems', part: 1 },
  { from: 8062, to: 8175, text: 'of', part: 1 },
  { from: 8175, to: 8550, text: 'climbing', part: 1 },
  { from: 8550, to: 9325, text: 'roses,', part: 1 },
  { from: 9425, to: 9612, text: 'which', part: 1 },
  { from: 9612, to: 9775, text: 'were', part: 1 },
  { from: 9775, to: 10100, text: 'so', part: 1 },
  { from: 10100, to: 10562, text: 'thick', part: 1 },
  { from: 10562, to: 10725, text: 'that', part: 1 },
  { from: 10725, to: 10875, text: 'they', part: 1 },
  { from: 10875, to: 11025, text: 'were', part: 1 },
  { from: 11025, to: 11400, text: 'matted', part: 1 },
  { from: 11400, to: 12125, text: 'together.', part: 1 },
];

export const VOICES_WORDS: readonly ClipWord[] = [
  { from: 60, to: 172, text: '“But', part: 0, who: 'alice' },
  { from: 172, to: 285, text: 'I', part: 0, who: 'alice' },
  { from: 285, to: 472, text: 'don’t', part: 0, who: 'alice' },
  { from: 472, to: 622, text: 'want', part: 0, who: 'alice' },
  { from: 622, to: 698, text: 'to', part: 0, who: 'alice' },
  { from: 698, to: 860, text: 'go', part: 0, who: 'alice' },
  { from: 860, to: 1160, text: 'among', part: 0, who: 'alice' },
  { from: 1160, to: 1460, text: 'mad', part: 0, who: 'alice' },
  { from: 1460, to: 2210, text: 'people,”', part: 0, who: 'alice' },
  { from: 2470, to: 2770, text: 'Alice', part: 1, who: 'narrator' },
  { from: 2770, to: 3545, text: 'remarked.', part: 1, who: 'narrator' },
  { from: 4155, to: 4480, text: '“Oh,', part: 2, who: 'cat', opens: true },
  { from: 4580, to: 4743, text: 'you', part: 2, who: 'cat' },
  { from: 4743, to: 5030, text: 'can’t', part: 2, who: 'cat' },
  { from: 5030, to: 5305, text: 'help', part: 2, who: 'cat' },
  { from: 5305, to: 5655, text: 'that,”', part: 2, who: 'cat' },
  { from: 5915, to: 6053, text: 'said', part: 3, who: 'narrator' },
  { from: 6053, to: 6140, text: 'the', part: 3, who: 'narrator' },
  { from: 6140, to: 6815, text: 'Cat:', part: 3, who: 'narrator' },
  { from: 7175, to: 7350, text: '“we’re', part: 4, who: 'cat' },
  { from: 7350, to: 7613, text: 'all', part: 4, who: 'cat' },
  { from: 7613, to: 7975, text: 'mad', part: 4, who: 'cat' },
  { from: 7975, to: 8325, text: 'here.', part: 4, who: 'cat' },
  { from: 8425, to: 8625, text: 'I’m', part: 4, who: 'cat' },
  { from: 8625, to: 9075, text: 'mad.', part: 4, who: 'cat' },
  { from: 9150, to: 9300, text: 'You’re', part: 4, who: 'cat' },
  { from: 9300, to: 9750, text: 'mad.”', part: 4, who: 'cat' },
  { from: 10360, to: 10497, text: '“How', part: 5, who: 'alice', opens: true },
  { from: 10497, to: 10597, text: 'do', part: 5, who: 'alice' },
  { from: 10597, to: 10685, text: 'you', part: 5, who: 'alice' },
  { from: 10685, to: 10885, text: 'know', part: 5, who: 'alice' },
  { from: 10885, to: 11060, text: 'I’m', part: 5, who: 'alice' },
  { from: 11060, to: 11710, text: 'mad?”', part: 5, who: 'alice' },
  { from: 11970, to: 12120, text: 'said', part: 6, who: 'narrator' },
  { from: 12120, to: 12795, text: 'Alice.', part: 6, who: 'narrator' },
  { from: 13405, to: 13593, text: '“You', part: 7, who: 'cat', opens: true },
  { from: 13593, to: 13955, text: 'must', part: 7, who: 'cat' },
  { from: 13955, to: 14330, text: 'be,”', part: 7, who: 'cat' },
  { from: 14590, to: 14728, text: 'said', part: 8, who: 'narrator' },
  { from: 14728, to: 14815, text: 'the', part: 8, who: 'narrator' },
  { from: 14815, to: 15490, text: 'Cat,', part: 8, who: 'narrator' },
  { from: 15800, to: 16063, text: '“or', part: 9, who: 'cat' },
  { from: 16063, to: 16237, text: 'you', part: 9, who: 'cat' },
  { from: 16237, to: 16463, text: 'wouldn’t', part: 9, who: 'cat' },
  { from: 16463, to: 16637, text: 'have', part: 9, who: 'cat' },
  { from: 16637, to: 16925, text: 'come', part: 9, who: 'cat' },
  { from: 16925, to: 17275, text: 'here.”', part: 9, who: 'cat' },
];
