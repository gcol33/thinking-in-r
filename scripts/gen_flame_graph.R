library(ggplot2)

# The function shown in chapter 28
slow_analysis <- function(n = 5e4) {
  x <- rnorm(n)
  y <- 2 * x + rnorm(n, sd = 0.5)
  df <- data.frame(x = x, y = y)
  fit <- lm(y ~ x, data = df)

  residuals_copy <- c()
  for (i in seq_len(n)) {
    residuals_copy <- c(residuals_copy, fit$residuals[i])
  }
  summary(fit)
}

# Byte-compile up front so the compiler does not appear in the profile
slow_analysis <- compiler::cmpfun(slow_analysis)
set.seed(1)
invisible(slow_analysis(100))

prof_file <- tempfile(fileext = ".out")
Rprof(prof_file, interval = 0.005, gc.profiling = TRUE)
invisible(slow_analysis(5e4))
Rprof(NULL)

# Each sample is one line: the call stack, innermost call first
stacks <- readLines(prof_file)[-1]
stacks <- lapply(regmatches(stacks, gregexpr('"[^"]*"', stacks)),
                 function(s) rev(gsub('"', "", s)))
stacks <- Filter(function(s) length(s) > 0 && s[1] == "slow_analysis", stacks)

# Put identical stacks side by side, most frequent call first, so each call is
# drawn once and its width is its share of all samples
call_at <- function(depth) vapply(stacks, function(s) s[depth], character(1))
by_frequency <- function(x) {
  n <- table(x)
  ifelse(is.na(x), 0, -as.vector(n[x]))
}
sort_keys <- lapply(seq_len(max(lengths(stacks))), function(d) by_frequency(call_at(d)))
stacks <- stacks[do.call(order, sort_keys)]

# One rectangle per run of samples that share the stack up to a depth
frames <- do.call(rbind, lapply(seq_len(max(lengths(stacks))), function(depth) {
  key <- vapply(stacks, function(s) {
    if (length(s) < depth) NA_character_ else paste(s[seq_len(depth)], collapse = "\r")
  }, character(1))
  runs <- rle(ifelse(is.na(key), "", key))
  end <- cumsum(runs$lengths)
  keep <- runs$values != ""
  data.frame(
    label = sub(".*\r", "", runs$values[keep]),
    depth = depth,
    xmin = 100 * (end - runs$lengths)[keep] / length(stacks),
    xmax = 100 * end[keep] / length(stacks)
  )
}))

share <- aggregate(xmax - xmin ~ label + depth, frames, sum)
names(share)[3] <- "percent"
cat(length(stacks), "samples\n")
print(share[order(share$depth, -share$percent), ], row.names = FALSE)

palette <- c("#E8601C", "#E8A830", "#DD5544", "#E88A1C", "#E8B840", "#D9702B")
frames$fill <- palette[(match(frames$label, unique(frames$label)) - 1) %% length(palette) + 1]

wide <- frames[frames$xmax - frames$xmin > 20, ]
gc <- frames[frames$label == "<GC>", ][1, ]

p <- ggplot(frames) +
  geom_rect(aes(xmin = xmin, xmax = xmax, ymin = depth - 1, ymax = depth, fill = fill),
            color = "white", linewidth = 0.1) +
  geom_text(data = wide, aes((xmin + xmax) / 2, depth - 0.5, label = label),
            size = 12 / .pt, color = "grey10") +
  annotate("text", x = gc$xmax + 1, y = gc$depth - 0.5, label = "<GC>", hjust = 0,
           size = 12 / .pt, color = "grey10") +
  scale_fill_identity() +
  scale_x_continuous("Share of samples (%)", expand = c(0, 0)) +
  scale_y_continuous(NULL, breaks = NULL, limits = c(0, max(frames$depth) + 0.1),
                     expand = c(0, 0)) +
  theme_minimal(base_size = 12) +
  theme(
    panel.grid = element_blank(),
    axis.line.x = element_line(color = "grey40"),
    axis.ticks.x = element_line(color = "grey40"),
    axis.text = element_text(size = 12, color = "grey10"),
    plot.margin = margin(8, 14, 6, 8),
    plot.background = element_rect(fill = "white", color = NA)
  )

ggsave(here::here("images", "flame_graph.png"), plot = p,
       width = 7, height = 2.6, dpi = 250, bg = "white")
