#!/usr/bin/env Rscript

# Join Sample -> master NGS_LW_ID -> master Key -> Submitting_Sample_Id.
# Only join columns are configured; every GISAID column is copied dynamically.
main <- function() {
  args <- commandArgs(trailingOnly = TRUE)
  if (!length(args) || any(args %in% c("--help", "-h"))) {
    cat(paste0(
      "Usage: Rscript merge_gisaid_analysis.R --master master.csv ",
      "--analysis analysis.csv --gisaid gisaid.xls [options]\n\n",
      "  --output FILE            Default: <analysis>_with_gisaid.csv\n",
      "  --sample-column NAME     Default: Sample\n",
      "  --master-id-column NAME  Default: NGS_LW_ID\n",
      "  --master-key-column NAME Default: Key\n",
      "  --gisaid-key-column NAME Default: Submitting_Sample_Id\n",
      "  --master-sep CHAR        Default: ;\n",
      "  --analysis-sep CHAR      Default: , (also used for output)\n",
      "  --help, -h               Show this help\n"
    ))
    return(invisible(NULL))
  }
  opts <- list(
    master = NULL, analysis = NULL, gisaid = NULL, output = NULL,
    `sample-column` = "Sample", `master-id-column` = "NGS_LW_ID",
    `master-key-column` = "Key", `gisaid-key-column` = "Submitting_Sample_Id",
    `master-sep` = ";", `analysis-sep` = ","
  )
  if (length(args) %% 2L) stop("Each parameter needs a value.", call. = FALSE)
  for (i in seq.int(1L, length(args), by = 2L)) {
    key <- sub("^--", "", args[i])
    if (!startsWith(args[i], "--") || !key %in% names(opts)) {
      stop("Unknown parameter: ", args[i], call. = FALSE)
    }
    if (!nzchar(args[i + 1L]) || startsWith(args[i + 1L], "--")) {
      stop("Missing value for ", args[i], call. = FALSE)
    }
    opts[[key]] <- args[i + 1L]
  }
  for (key in c("master", "analysis", "gisaid")) {
    if (is.null(opts[[key]])) stop("Missing --", key, call. = FALSE)
    if (!file.exists(opts[[key]])) stop("File not found: ", opts[[key]], call. = FALSE)
  }
  for (key in c("master-sep", "analysis-sep")) {
    if (nchar(opts[[key]], type = "bytes") != 1L) {
      stop("--", key, " must be one character.", call. = FALSE)
    }
  }
  if (is.null(opts$output)) {
    opts$output <- paste0(tools::file_path_sans_ext(opts$analysis), "_with_gisaid.csv")
  }
  inputs <- vapply(opts[c("master", "analysis", "gisaid")], normalizePath, "")
  if (normalizePath(opts$output, mustWork = FALSE) %in% inputs) {
    stop("Output must be a different file from the inputs.", call. = FALSE)
  }
  if (!requireNamespace("readxl", quietly = TRUE)) {
    stop("Install readxl first: install.packages('readxl')", call. = FALSE)
  }

  read_csv <- function(path, sep) {
    read.table(path, header = TRUE, sep = sep, quote = "\"", comment.char = "",
               colClasses = "character", check.names = FALSE, row.names = NULL,
               na.strings = character(), stringsAsFactors = FALSE,
               fileEncoding = "UTF-8-BOM", fill = FALSE)
  }
  master <- read_csv(opts$master, opts[["master-sep"]])
  analysis <- read_csv(opts$analysis, opts[["analysis-sep"]])
  gisaid <- as.data.frame(readxl::read_excel(
    opts$gisaid, sheet = 1, col_types = "text", trim_ws = FALSE,
    .name_repair = "minimal"
  ), stringsAsFactors = FALSE)
  check_columns <- function(data, required, label) {
    if (anyNA(names(data)) || any(!nzchar(names(data))) || anyDuplicated(names(data))) {
      stop(label, " has empty or duplicate column names.", call. = FALSE)
    }
    missing <- setdiff(required, names(data))
    if (length(missing)) {
      stop(label, " is missing: ", paste(missing, collapse = ", "), call. = FALSE)
    }
  }
  check_columns(master, c(opts[["master-id-column"]], opts[["master-key-column"]]), "Master CSV")
  check_columns(analysis, opts[["sample-column"]], "Analysis CSV")
  check_columns(gisaid, opts[["gisaid-key-column"]], "GISAID export")

  # Normalize only matching keys; preserve the original columns and their values.
  clean_key <- function(x) {
    x <- trimws(x)
    x[is.na(x)] <- ""
    x
  }
  bridge <- unique(data.frame(
    sample = clean_key(master[[opts[["master-id-column"]]]]),
    key = clean_key(master[[opts[["master-key-column"]]]]),
    stringsAsFactors = FALSE
  ))
  bridge <- bridge[nzchar(bridge$sample), , drop = FALSE]
  if (anyDuplicated(bridge$sample)) {
    stop("Master maps the same sample ID to different keys.", call. = FALSE)
  }
  # Collapse identical records, but never arbitrarily choose between different ones.
  gisaid <- unique(gisaid)
  export_keys <- clean_key(gisaid[[opts[["gisaid-key-column"]]]])
  gisaid <- gisaid[nzchar(export_keys), , drop = FALSE]
  export_keys <- export_keys[nzchar(export_keys)]
  if (anyDuplicated(export_keys)) {
    stop("GISAID has different records for the same sample key.", call. = FALSE)
  }
  master_rows <- match(clean_key(analysis[[opts[["sample-column"]]]]), bridge$sample)
  export_rows <- match(bridge$key[master_rows], export_keys)
  extra <- gisaid[export_rows, , drop = FALSE]

  # Retain GISAID names unless they collide with existing analysis columns.
  extra_names <- names(extra)
  overlap <- extra_names %in% names(analysis)
  extra_names[overlap] <- paste0(extra_names[overlap], ".gisaid")
  combined_names <- make.unique(c(names(analysis), extra_names), sep = ".")
  names(extra) <- tail(combined_names, ncol(extra))
  result <- cbind(analysis, extra)
  write.table(result, opts$output, sep = opts[["analysis-sep"]], row.names = FALSE,
              na = "", quote = TRUE, qmethod = "double", fileEncoding = "UTF-8")
  message("Wrote ", opts$output, ": ", ncol(extra), " GISAID columns added; ",
          sum(!is.na(export_rows)), "/", nrow(analysis), " analysis rows matched. ",
          sum(is.na(master_rows)), " rows missing from master; ",
          sum(!is.na(master_rows) & is.na(export_rows)), " rows missing from GISAID.")
}

tryCatch(main(), error = function(e) {
  message("Error: ", conditionMessage(e))
  quit(status = 1L)
})
