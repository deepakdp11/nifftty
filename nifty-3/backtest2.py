import dash
from dash import dcc, html
import pandas as pd
import plotly.graph_objs as go
from dash import Input, Output
import dash_bootstrap_components as dbc

# File path for Bollinger Band data CSV
bollinger_band_file = 'bolliger_band_data.csv'

def generate_signal(put_close, put_upper_band,put_lower_band, put_bandwidth, put_percent_b, call_close,call_upper_band, call_lower_band, call_bandwidth, call_percent_b):
    # Bullish Setup
    if put_close > call_upper_band :
        return 'buy'
    # Bearish Setup
    elif call_close < put_lower_band:
        return 'sell'
    # Bullish Exit
    elif put_percent_b >= 0.5:
        return 'exit_buy'
    # Bearish Exit
    elif call_percent_b <= 0.5:
        return 'exit_sell'
    

def generate_signals():
    try:
        # Load historical Bollinger Band data from CSV
        bollinger_data = pd.read_csv(bollinger_band_file)

        # Define a constant y-value for plotting signals at the same level
        # signal_level = 1

        # Prepare lists to hold the results for plotting
        times = []
        buy_signals = []
        sell_signals = []
        exit_buy_signals = []
        exit_sell_signals = []

        # Iterate through the historical data
        for i in range(len(bollinger_data)):
            # Fetch the latest indicators
            put_close = bollinger_data['sma_puts'].iloc[i]  # Using SMA as the closing price for puts
            put_upper_band = bollinger_data['upper_band_puts'].iloc[i]
            put_lower_band = bollinger_data['lower_band_puts'].iloc[i]
            put_bandwidth = bollinger_data['bandwidth_puts'].iloc[i]
            put_percent_b = bollinger_data['bollinger_percent_b_puts'].iloc[i]

            call_close = bollinger_data['sma_calls'].iloc[i]  # Using SMA as the closing price for calls
            call_upper_band = bollinger_data['upper_band_calls'].iloc[i]
            call_lower_band = bollinger_data['lower_band_calls'].iloc[i]
            call_bandwidth = bollinger_data['bandwidth_calls'].iloc[i]
            call_percent_b = bollinger_data['bollinger_percent_b_calls'].iloc[i]

            # Generate the signal
            signal = generate_signal(put_close, put_upper_band,put_lower_band, put_bandwidth, put_percent_b,
                                     call_close,call_upper_band,call_lower_band, call_bandwidth, call_percent_b)

            # Record the time and signals
            time = bollinger_data['time'].iloc[i]
            times.append(time)

            if signal == 'buy':
                buy_signals.append(1)  # Set buy signal at a fixed y-level
                sell_signals.append(None)
                exit_buy_signals.append(None)
                exit_sell_signals.append(None)
            elif signal == 'sell':
                sell_signals.append(2)  # Set sell signal at a fixed y-level
                buy_signals.append(None)
                exit_buy_signals.append(None)
                exit_sell_signals.append(None)
            elif signal == 'exit_buy':
                exit_buy_signals.append(1.5)  # Set exit buy signal at a fixed y-level
                buy_signals.append(None)
                sell_signals.append(None)
                exit_sell_signals.append(None)
            elif signal == 'exit_sell':
                exit_sell_signals.append(2.5)  # Set exit sell signal at a fixed y-level
                buy_signals.append(None)
                sell_signals.append(None)
                exit_buy_signals.append(None)
            else:
                buy_signals.append(None)
                sell_signals.append(None)
                exit_buy_signals.append(None)
                exit_sell_signals.append(None)

        return times, buy_signals, sell_signals, exit_buy_signals, exit_sell_signals

    except Exception as e:
        print(f"Error generating signals: {e}")
        return [], [], [], [], []


# Initialize the Dash app
app = dash.Dash(__name__)

# Define the layout with background color and graph-specific styles
app.layout = dbc.Container([
    dbc.Row([
        dbc.Col(html.H4('Bollinger Band Buy/Sell/Exit Signals'),
                width={'size': 6, 'offset': 3},
                className='text-center mt-4 mb-4')
    ]),
    
    dbc.Row([
                dcc.Graph(
                    id='signals-graph',
                    style={'height': '90vh', 'width': '100vw', 'backgroundColor': '#2c3e50','padding': 0, 'margin': 0}, 
                    config={
                                'displayModeBar': True,
                                'scrollZoom': True,
                                'displaylogo': False
                            }
                )
    ], className='mb-4', id='signal-graph-container'),

    # Interval component for refreshing the data every 10 seconds
    dcc.Interval(
        id='interval-component',
        interval=10*1000,  # 10 seconds in milliseconds
        n_intervals=0  # Initial number of intervals
    )

], fluid=True, style={'backgroundColor': '#2c3e50', 'padding': 0, 'margin': 0, 'height': '100vh'})

# Callback to update the graph periodically
@app.callback(
    Output('signals-graph', 'figure'),
    Input('interval-component', 'n_intervals')
)

def update_graph(n):
    # Generate signals based on the latest CSV data
    times, buy_signals, sell_signals, exit_buy_signals, exit_sell_signals = generate_signals()

    # Update the graph
    figure = {
        'data': [
            go.Scatter(
                x=times,
                y=buy_signals,
                mode='markers',
                marker=dict(color='blue', size=10, symbol='triangle-up'),  # Triangle up for buy
                name='Buy Signal',
                text='Buy'
            ),
            go.Scatter(
                x=times,
                y=sell_signals,
                mode='markers',
                marker=dict(color='red', size=10, symbol='triangle-down'),  # Triangle down for sell
                name='Sell Signal',
                text='Sell'
            ),
            go.Scatter(
                x=times,
                y=exit_buy_signals,
                mode='markers',
                marker=dict(color='green', size=10, symbol='square'),  # Square for exit buy
                name='Exit Buy',
                text='Exit Buy'
            ),
            go.Scatter(
                x=times,
                y=exit_sell_signals,
                mode='markers',
                marker=dict(color='orange', size=10, symbol='circle'),  # Circle for exit sell
                name='Exit Sell',
                text='Exit Sell'
            )
        ],
        'layout': go.Layout(
            title='Bollinger Band Buy/Sell/Exit Signals',
            xaxis={
                'title': 'Time',
                'showgrid': True,  # Enable grid lines
                'zeroline': True  # Show zero line
            },
            yaxis={
                'title': 'Signals',
                'showgrid': True,
                'zeroline': True,
                'tickvals': [1, 2, 1.5, 2.5],  # Specify the tick values you want
                'ticktext': ['Signals'],  # Single level for all signals
                'range': [0, 3] , # Limit the y-axis range for better visualization
                'side':'right'
            },
            autosize=True,
            uirevision='constant',
            hovermode='closest',
            plot_bgcolor='#1f1f1f',
            paper_bgcolor='#1f1f1f',
            font=dict(color='white'),
            margin=dict(t=50, l=40, r=50, b=50),
        )
    }

    return figure

if __name__ == '__main__':
    port = input("Enter the port number you want to run the server on (default is 8050): ") or "8050"
    app.run_server(debug=True, port=int(port))

