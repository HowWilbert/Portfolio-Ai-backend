# Network Intrusion Detection API: Project Report

FICTIONAL SAMPLE DOCUMENT for development and testing. Author: Jordan Sample (fictional). Personal project, December 2024 to February 2025.

## Overview

The Network Intrusion Detection API is a personal project that classifies network connection records as normal traffic or as one of several attack types. It exposes a trained machine learning model through a REST API so that other tools can submit traffic records and receive a prediction with a confidence score. I built the project alone, outside of any course or job.

## Dataset

The model was trained on the public NSL-KDD dataset, a cleaned version of the KDD Cup 1999 network intrusion data. It contains about 125,000 training records and 22,000 test records, each described by 41 features such as connection duration, protocol type, bytes transferred and the number of failed login attempts. Attacks are grouped into four families: denial of service, probing, remote-to-local and user-to-root.

## Data Preparation

Categorical features such as protocol type and service were one-hot encoded and numeric features were standardised. The dataset is heavily imbalanced: user-to-root attacks make up less than one percent of the records. To handle class imbalance I used class weights during training and evaluated with macro-averaged metrics, so that rare attack classes count as much as common ones.

## Modelling

I compared logistic regression, a random forest and gradient boosting using five-fold cross-validation. The random forest gave the best balance of accuracy and inference speed and was selected for deployment. Hyperparameters were tuned with grid search over tree depth and the number of estimators. Experiments were tracked with MLflow, recording parameters, metrics and the trained model artifact for every run.

## API Design

The service is written in Python with FastAPI. A POST endpoint accepts a batch of traffic records as JSON, validates every field with Pydantic schemas, and returns a predicted label and probability for each record. Every prediction is logged to a PostgreSQL table together with the model version that produced it, so results can be audited later. Interactive API documentation is generated automatically by FastAPI.

## Deployment

The API and the model are packaged together in a Docker image, and a docker-compose file starts the API alongside a PostgreSQL database for local use. The project was never deployed to a cloud provider; it runs locally or on any machine with Docker installed.

## Results

On the held-out NSL-KDD test set the random forest reached 94 percent accuracy and a macro-averaged F1-score of 0.81. The F1-score for the rare user-to-root class was much lower, at 0.42, because there are so few training examples. The API answers a batch of 100 records in about 40 milliseconds on a laptop.

## Limitations and Future Work

NSL-KDD is an old dataset and does not reflect modern traffic, encrypted protocols or recent attack techniques, so the model would need retraining on current data before any real use. The model has not been tested against adversarial inputs. Future work includes adding authentication to the API and monitoring for data drift.
