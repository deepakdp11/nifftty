import dash
from dash import dcc, html
import pandas as pd
import plotly.graph_objs as go
from dash import Dash, dcc, html, Input, Output
import dash_bootstrap_components as dbc

# File paths for RSI, MACD, and Stochastic Oscillator CSVs
rsi_file = 'rsi_data.csv'
macd_file = 'macd_data.csv'
stoch_file = 'stochastic_data.csv'

def generate_signal(call_rsi, put_rsi, macd_call, macd_puts, k_call, k_put):
    """Generate a signal based on the indicators. Return 'hold' if any value is missing."""
    if pd.isna(call_rsi) or pd.isna(put_rsi) or pd.isna(macd_call) or pd.isna(macd_puts) or pd.isna(k_call) or pd.isna(k_put):
        return 'hold'
    
    if call_rsi >60 and put_rsi<30 and macd_call > macd_puts and k_call > k_put:
        return 'sell'
    elif call_rsi <30 and put_rsi>60 and macd_puts > macd_call and k_put > k_call:
        return 'buy'
    else:
        return 'hold'

def generate_signals():
    try:
        # Load historical data from all files
        rsi_data = pd.read_csv(rsi_file)
        macd_data = pd.read_csv(macd_file)
        stoch_data = pd.read_csv(stoch_file)

        # Ensure all dataframes have the same length
        if not (len(rsi_data) == len(macd_data) == len(stoch_data)):
            raise ValueError("Data length mismatch among RSI, MACD, and Stochastic CSVs")

        # Prepare lists to hold the results for plotting
        times = []
        buy_signals = []
        sell_signals = []

        # Iterate through the historical data
        for i in range(len(rsi_data)):
            # Fetch the latest indicators
            call_rsi = rsi_data['rsi_call'].iloc[i]
            put_rsi = rsi_data['rsi_puts'].iloc[i]
            
            macd_call = macd_data['macd_call'].iloc[i]
            macd_puts = macd_data['macd_puts'].iloc[i]
            
            k_call = stoch_data['%K_calls'].iloc[i]
            k_put = stoch_data['%K_Puts'].iloc[i]

            # Generate the signal
            signal = generate_signal(call_rsi, put_rsi, macd_call, macd_puts, k_call, k_put)

            # Record the time and signals
            time = rsi_data['time'].iloc[i]
            times.append(time)

            if signal == 'buy':
                buy_signals.append(1)  # Use 1 for 'buy'
                sell_signals.append(None)  # No sell signal
            elif signal == 'sell':
                sell_signals.append(1)  # Use 1 for 'sell'
                buy_signals.append(None)  # No buy signal
            else:
                buy_signals.append(None)  # Use None for 'hold'
                sell_signals.append(None)  # Use None for 'hold'

        return times, buy_signals, sell_signals

    except Exception as e:
        print(f"Error generating signals: {e}")
        return [], [], []

# Initialize the Dash app
app = dash.Dash(__name__)

# Define the layout with background color and graph-specific styles
app.layout = dbc.Container([
    dbc.Row([
        dbc.Col(html.H4('Buy and Sell Signals'),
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
    ] ,className='mb-4', id='signal-graph-container'),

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
    times, buy_signals, sell_signals = generate_signals()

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
            )
        ],
        'layout': go.Layout(
            # template="seaborn",
            title='Buy and Sell Signals Over Time',
            xaxis={
                'title': 'Time',
                'showgrid': True,  # Enable grid lines
                'zeroline': True  # Show zero line
            },
            yaxis={
                'title': 'Signal',
                'tickvals': [1], 
                'ticktext': ['Buy/Sell'], 
                'range': [0, 2],  # Set y-axis range
                'showgrid': True,  # Enable grid lines
                'zeroline': True  # Show zero line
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
    # Prompt the user to enter the port number
    port = input("Please enter the port number to run the app (default: 8050): ")
    
    # Validate and set default port if empty
    if not port:
        port = 8050
    else:
        port = int(port)
    
    app.run_server(debug=True, port=port)
