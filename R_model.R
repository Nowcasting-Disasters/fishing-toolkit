# Define a user-specific library path
user_lib <- Sys.getenv("R_LIBS_USER")
cat("User-specific library path:", user_lib, "\n")

if (!dir.exists(user_lib)) {
  dir.create(user_lib, recursive = TRUE)
}

# Redirect warnings and messages to stdout
sink(stdout(), type = "message")
options(warn = 1)

# Set a CRAN mirror
options(repos = c(CRAN = "https://cran.r-project.org"))

# Install and load necessary packages to the user-specific library path
if (!require("readr", lib.loc = user_lib)) install.packages("readr", lib = user_lib, dependencies = TRUE)
if (!require("VGAM", lib.loc = user_lib)) install.packages("VGAM", lib = user_lib, dependencies = TRUE)
if (!require("shrinkTVP", lib.loc = user_lib)) install.packages("shrinkTVP", lib = user_lib, dependencies = TRUE)

# Load the packages from the user-specific library path
library(readr, lib.loc = user_lib)
library(VGAM, lib.loc = user_lib)
library(shrinkTVP, lib.loc = user_lib)

args <- commandArgs(trailingOnly = TRUE)
country <- args[1]
year <- args[2]
root_path <- ifelse(length(args) >= 3, args[3], getwd())
graph_path <- file.path(root_path, "graphs", country, year)

# Create the directory if it does not exist
if (!dir.exists(graph_path)) {
  dir.create(graph_path, recursive = TRUE)
}

# Print to check if country, year, and graph path are correctly received
cat("Arguments received:\n")
cat("Country:", country, "\n")
cat("Year:", year, "\n")
cat("Root path:", root_path, "\n")
cat("Graph path:", graph_path, "\n")

# Modify the file path dynamically based on the country and year
file_path <- file.path(root_path, "output", paste0(country, "_logdatadf_py_new_", year, "_all.csv"))

# Print to check the file path
cat("File path:", file_path, "\n")

# Check if the file exists before trying to read it
if (!file.exists(file_path)) {
    stop("File does not exist")
}

# Read the CSV file
logdatadf_py <- read.csv(file_path)

# Dynamically generate formulas based on the column names in logdatadf_py
ground_columns <- grep("^ground_\\d+$", names(logdatadf_py), value = TRUE)
distance_columns <- grep("^distance_\\d+$", names(logdatadf_py), value = TRUE)

# Define the formulas to use
# Hierarchical Bayesian Lasso model formula for boats fishing
hierarchical_formula <- boats_fishing ~ stm_spd_mean

# Bayesian Lasso model formulas for grounds and distance
bayesian_formulas <- list()
for (i in seq_along(ground_columns)) {
  formula <- as.formula(paste(ground_columns[i], "~ stm_spd_mean +", distance_columns[i]))
  bayesian_formulas <- append(bayesian_formulas, list(formula))
}

# Function to fit hierarchical Bayesian Lasso model and save plots
fit_and_save_hierarchical_lasso <- function(formula, data, sv = FALSE, file_prefix = "hierlasso") {
  # Fit the hierarchical Bayesian Lasso model
  res_hierlasso <- shrinkTVP(formula, data = data, sv = sv, niter = 70000, nburn = 20000, display_progress = TRUE)

  # Extract ground number from the formula if available
  ground_name <- if (grepl("ground_", deparse(formula))) {
    gsub(".*ground_(\\d+).*", "\\1", deparse(formula))
  } else {
    "all_grounds"
  }

  # Save the plots with updated width and height
  png(file.path(graph_path, paste0(file_prefix, "_model_plot_", ground_name, ".png")), width = 1600, height = 1000, res = 200)
  plot(res_hierlasso)
  dev.off()

  png(file.path(graph_path, paste0(file_prefix, "_shrinkage_plot_", ground_name, ".png")))
  plot(res_hierlasso$theta_sr)
  dev.off()

  # Summarize and return the model
  summary(res_hierlasso)
  return(res_hierlasso)
}

# Function to fit Bayesian Lasso model and save plots
fit_and_save_Bayesian_lasso <- function(formula, data, sv = FALSE, file_prefix = paste0("bayesian_lasso_", country, "_", year)) {
  # Fit the Bayesian Lasso model
  res_bayslasso <- shrinkTVP(formula, data = data, sv = sv, niter = 70000, nburn = 20000,
                             learn_a_xi = FALSE, learn_a_tau = FALSE, a_xi = 3, a_tau = 3,
                             learn_kappa2 = FALSE, learn_lambda2 = FALSE, kappa2 = 100, lambda2 = 100,
                             display_progress = TRUE)

  # Extract ground number from the formula
  ground_number <- if (grepl("ground_", deparse(formula))) {
    gsub(".*ground_(\\d+).*", "\\1", deparse(formula))
  } else {
    "all_grounds"
  }

  # Save the plots
  png(file.path(graph_path, paste0(file_prefix, "_model_plot_ground_", ground_number, ".png")))
  plot(res_bayslasso)
  dev.off()

  png(file.path(graph_path, paste0(file_prefix, "_shrinkage_plot_ground_", ground_number, ".png")))
  plot(res_bayslasso$theta_sr)
  dev.off()

  # Summarize and return the model
  summary(res_bayslasso)
  return(res_bayslasso)
}

# Apply hierarchical Bayesian Lasso model to boats fishing
cat("Fitting and summarizing hierarchical Bayesian Lasso model for formula: ", deparse(hierarchical_formula), "\n")
results_hierlasso <- fit_and_save_hierarchical_lasso(hierarchical_formula, data = logdatadf_py, file_prefix = "hierlasso_boats_fishing")

# Apply Bayesian Lasso models to each formula
results_bayslasso <- list()
results_hierlasso_bayesian <- list()
for (i in seq_along(bayesian_formulas)) {
  cat("Fitting and summarizing Bayesian Lasso model for formula", i, "\n")
  result_bayslasso <- fit_and_save_Bayesian_lasso(bayesian_formulas[[i]], data = logdatadf_py, file_prefix = "bayesian_lasso")
  results_bayslasso[[i]] <- result_bayslasso

  cat("Fitting and summarizing hierarchical Bayesian Lasso model for formula", i, "\n")
  result_hierlasso <- fit_and_save_hierarchical_lasso(bayesian_formulas[[i]], data = logdatadf_py, file_prefix = "hierlasso")
  results_hierlasso_bayesian[[i]] <- result_hierlasso
}

cat("Model fitting and summarization completed successfully!\n")
