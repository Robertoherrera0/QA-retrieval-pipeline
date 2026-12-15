from pathlib import Path

path = Path("loadgen/loadgen.py")
text = path.read_text()

old = (
    "    gaps = rng.exponential(1 / args.rate, size=int(args.rate * args.duration * 3) + 100)\n"
    "    arrivals = np.cumsum(gaps)\n"
    "    arrivals = arrivals[arrivals < args.duration]\n"
)
new = "    arrivals = make_arrivals(args)\n"
assert old in text
text = text.replace(old, new)

func = '''def make_arrivals(args):
    rng = np.random.default_rng(args.seed)
    if not args.peak:
        gaps = rng.exponential(1 / args.rate, size=int(args.rate * args.duration * 3) + 100)
        arrivals = np.cumsum(gaps)
        return arrivals[arrivals < args.duration]
    half = args.duration / 2
    gaps = rng.exponential(1 / args.peak, size=int(args.peak * args.duration * 1.5) + 100)
    times = np.cumsum(gaps)
    times = times[times < args.duration]
    rate = args.low + (args.peak - args.low) * (1 - np.abs(times - half) / half)
    return times[rng.random(len(times)) < rate / args.peak]


async def run(args):
'''
assert "async def run(args):\n" in text
text = text.replace("async def run(args):\n", func, 1)

old = '    p.add_argument("--rate", type=float, required=True)\n'
new = (
    '    p.add_argument("--rate", type=float, default=0.0)\n'
    '    p.add_argument("--low", type=float, default=0.0)\n'
    '    p.add_argument("--peak", type=float, default=0.0)\n'
)
assert old in text
text = text.replace(old, new)
path.write_text(text)
print("patched")
